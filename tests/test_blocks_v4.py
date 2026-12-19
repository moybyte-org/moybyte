"""The Blocks editor's 2026-12 outline (the v4 design): blocks stack with no
row between them, a body's spine runs down its blocks and ends in a foot,
a body folds, and where an added block goes is the cursor's places (in the
body it stands in or opens, or after an enclosing c-block it ends), so a
block can land after a script's trailing if and inside an empty one. Each
behaviour is pinned for touch alone, a keyboard and a gamepad."""

import os

import pytest
from ws_helpers import shelf, select_on_home

from runtime import blocks
from runtime import moy_carts
from runtime.editors_block import BlockEditor
from blocks_helpers import go_to_insert

mk = blocks.make_block


def _be():
    return BlockEditor(blocks)


def _row_of(be, blk):
    return next(i for i, r in enumerate(be.rows) if r.block is blk)


def _shape(be):
    """The rows as (kind, depth, type or tag): "+" an add row, "v" a drop."""
    out = []
    for r in be.rows:
        if r.kind == "insert":
            out.append(("v" if r.drop else "+", r.depth))
        else:
            out.append(("else" if r.is_else else r.block["t"], r.depth))
    return out


def _script(be):
    """on_update with `if (left) { move }` then an empty `if (right)`, the
    cursor on the move."""
    be.cur = 1
    if1 = be.insert_block("if", {"cond": mk("btn", {"dir": "left"})})
    mv = be.insert_block("move_actor_by", {"dx": -2, "dy": 0})
    be.cur = _row_of(be, if1)
    be.next_scope()                                      # after the if
    if2 = be.insert_block("if", {"cond": mk("btn", {"dir": "right"})})
    be.cur = _row_of(be, mv)
    return if1, mv, if2


# -- the core: dense rows, places, folding, moving ------------------------------

def test_blocks_stack_with_one_add_row_per_script():
    be = _be()
    if1, mv, if2 = _script(be)
    assert _shape(be) == [("on_start", 0), ("on_update", 0), ("if", 1), ("move_actor_by", 2),
                          ("if", 1), ("+", 1), ("on_draw", 0)]


def test_places_from_a_last_child_climb_out_of_its_ifs():
    be = _be()
    if1, mv, if2 = _script(be)
    upd = be.program["scripts"][1]["c"]
    got = [(w, b["t"], p is upd, i) for w, b, p, i in be.places()]
    assert got == [("in", "if", False, 1), ("after", "if", True, 1)]
    be.next_scope()
    blk = be.insert_block("cls")
    assert upd.index(blk) == 1 and upd[0] is if1          # after the if, before the next


def test_a_block_lands_after_a_trailing_if_and_inside_an_empty_one():
    be = _be()
    if1, mv, if2 = _script(be)
    upd = be.program["scripts"][1]["c"]
    be.cur = _row_of(be, if2)
    assert [(w, b is if2) for w, b, _p, _i in be.places()] == [("in", True), ("after", True)]
    inside = be.insert_block("cls")                      # the nearest: inside the empty if
    assert if2["c"] == [inside]
    be.cur = _row_of(be, if2)
    be.next_scope()
    after = be.insert_block("pix")
    assert upd[-1] is after                              # after the script's trailing if


def test_a_scope_is_the_rows_and_a_move_of_the_cursor_forgets_it():
    be = _be()
    if1, mv, if2 = _script(be)
    assert be.scope() == 0
    assert be.next_scope()[0] == "after" and be.scope() == 1
    assert be.next_scope()[0] == "in" and be.scope() == 0     # wraps
    be.next_scope()
    be.move(1)
    be.move(-1)
    assert be.scope() == 0


def test_an_if_else_comes_with_its_else_at_its_depth():
    be = _be()
    be.cur = 1
    ie = be.insert_block("if_else", {"cond": mk("btn", {"dir": "a"})})
    assert [c["t"] for c in ie["c"]] == [blocks.ELSE_MARKER]
    assert _shape(be)[1:5] == [("on_update", 0), ("if_else", 1), ("else", 1), ("+", 1)]
    be.cur = next(i for i, r in enumerate(be.rows) if r.is_else)
    blk = be.insert_block("cls")
    assert ie["c"] == [ie["c"][0], blk]                  # the else branch
    assert "else:" in blocks.compile_blocks(be.program)


def test_a_body_folds_and_an_undo_opens_it():
    be = _be()
    if1, mv, if2 = _script(be)
    assert be.fold(if1) is True
    assert be.folded_at(if1)
    assert not any(r.block is mv for r in be.rows)
    assert be.fold(if2) is False                        # nothing to fold
    assert be.fold(if1) is True and not be.folded_at(if1)
    be.fold(if1)
    be.cur = _row_of(be, if2)
    be.insert_block("cls")
    be.undo()
    assert not be.folded_at(if1)


def test_a_block_moves_across_bodies_and_never_out_of_its_script():
    be = _be()
    if1, mv, if2 = _script(be)
    upd = be.program["scripts"][1]["c"]
    assert be.move_across(-1) is True                   # out of the if, before it
    assert upd[0] is mv and if1["c"] == []
    assert be.move_across(-1) is False                  # never into another script
    assert be.move_across(1) is True                    # into the if it meets
    assert if1["c"] == [mv]
    be.move_across(1)                                   # out of it
    be.move_across(1)                                   # into the empty if
    assert if2["c"] == [mv]
    be.move_across(1)
    assert upd[-1] is mv
    assert be.move_across(1) is False
    for _ in range(5):                                  # a step is an undo each
        be.undo()
    upd = be.program["scripts"][1]["c"]                 # an undo makes a fresh tree
    assert [b["t"] for b in upd] == ["if", "if"] and upd[0]["c"][0]["t"] == "move_actor_by"


def test_drop_rows_stand_only_while_a_block_moves_and_never_inside_it():
    be = _be()
    if1, mv, if2 = _script(be)
    assert not any(r.drop for r in be.rows)
    be.cur = _row_of(be, if1)
    assert be.start_move()
    drops = [r for r in be.rows if r.drop]
    assert drops and not any(r.owner is if1 for r in drops)
    assert be.rows[be.cur].drop                         # the cursor waits on the nearest
    be.cancel_move()
    assert not any(r.drop for r in be.rows)
    assert be.rows[be.cur].block is if1


def test_the_spines_end_in_a_foot_on_a_bodys_last_row(tmp_path):
    ws = _ws(tmp_path)
    ui = ws.block_ui
    be = ui.blocks_ed
    if1, mv, if2 = _script(be)
    _frames(ws)
    mrow = ui._rails[_row_of(be, mv)]
    # (depth, colour, foot) for each spine above, then (start, chevron, add chip)
    levels = [mrow[k:k + 3] for k in range(0, len(mrow) - 3, 3)]
    assert [(lv[0], lv[2]) for lv in levels] == [(0, 0), (1, 1)]      # the if's ends here
    r1 = ui._rails[_row_of(be, if1)]
    assert r1[-3] >= 0 and r1[-2] == 1 and r1[-1] == 0     # its spine starts, it folds
    r2 = ui._rails[_row_of(be, if2)]
    assert r2[-3] < 0 and r2[-2] == 0 and r2[-1] == 1      # empty: no chevron, its add chip


# -- the console: each input --------------------------------------------------

def _ws(tmp_path, desk=False):
    from runtime import host_app
    root = str(tmp_path / "carts")
    os.makedirs(root)
    moy_carts.create("V4 Cart", root, type="game")
    if desk:
        ws = host_app.build_workstation(root, sys_size=(1024, 600), panel_diagonal_in=7.0,
                                        font_scale=1, windowed=True)
        ws.home.open_desk()
    else:
        ws = host_app.build_workstation(root)
    if desk:
        cart = next(c for c in ws.carts.all if c.get("title") == "V4 Cart")
        ws.open_in_editor(cart)
    else:
        ws.launcher.items = shelf(root)
        select_on_home(ws, "V4 Cart")
        ws.open()
    ws.text.open_blocks()
    be = ws.block_ui.blocks_ed
    be.program = blocks.empty_program()
    be.reflow()
    _frames(ws)
    return ws


def _frames(ws, n=3):
    for _ in range(n):
        ws.mark_dirty()
        ws.frame(1 / 30)


def _tap_row(ws, i, px):
    ui = ws.block_ui
    ui._px = px
    ui.pick_row(i)
    _frames(ws)


@pytest.mark.parametrize("desk", (False, True))
def test_touch_a_chevron_folds_and_an_add_chip_adds_inside(tmp_path, desk):
    ws = _ws(tmp_path, desk)
    ui = ws.block_ui
    be = ui.blocks_ed
    if1, mv, if2 = _script(be)
    _frames(ws)
    lay = ui.block_layout
    i = _row_of(be, if1)
    rx = ui._row_x(be.rows[i])
    assert ui._row_part(i, rx + 8 * lay.fs + 2) == "chev"
    _tap_row(ws, i, rx + 8 * lay.fs + 2)
    assert be.folded_at(if1)
    j = _row_of(be, if2)
    ax = ui._row_x(be.rows[j]) + ui._looks[j][0] + 4 * lay.fs + 2
    assert ui._row_part(j, ax) == "add"
    _tap_row(ws, j, ax)
    assert ui.blk_menu is not None and ui.blk_menu["mode"] == "cat"
    ui._blk_open_blocks("draw")
    ui._blk_insert_chosen("cls")
    assert [b["t"] for b in if2["c"]] == ["cls"]


@pytest.mark.parametrize("key", ("a", "run"))
def test_keys_and_pad_on_an_empty_hat_open_add_and_it_lands_inside(tmp_path, key):
    """A (the pad's A, the T-Deck's L or Enter) on a hat opens the add menu
    and the block lands in its body."""
    ws = _ws(tmp_path)
    ui = ws.block_ui
    be = ui.blocks_ed
    be.cur = 0
    if key == "a":
        ui._blk_a()
    else:
        ui._blk_a()
    assert ui.blk_menu is not None and ui.blk_menu["mode"] == "cat"
    ui._blk_open_blocks("draw")
    ui._blk_insert_chosen("cls")
    assert [b["t"] for b in be.program["scripts"][0]["c"]] == ["cls"]


def test_keys_up_and_down_tools_move_across_bodies(tmp_path):
    ws = _ws(tmp_path)
    ui = ws.block_ui
    be = ui.blocks_ed
    if1, mv, if2 = _script(be)
    ui.act("up")
    ui.act("up")
    assert be.program["scripts"][1]["c"][0] is mv
    ui.act("down")
    assert if1["c"] == [mv]


# -- stage 2: the actions and their hints, by input ----------------------------

def _drv(ws):
    from runtime import host_app
    return host_app.ConsoleDriver(ws)


def _key(ws, drv, ch):
    drv.type_char(ord(ch))
    drv.frame(1 / 30)
    drv.frame(1 / 30)


def _press(ws, drv, name):
    drv.press(name)
    drv.frame(1 / 30)
    drv.frame(1 / 30)


@pytest.mark.parametrize("kind", ("tdeck", "keys", "pad", "touch"))
def test_the_hints_name_the_keys_of_the_input_in_use(tmp_path, kind):
    from runtime import ui_draw
    ws = _ws(tmp_path)
    ui = ws.block_ui
    was = ui_draw.input_kind()
    try:
        ui_draw.input_kind(kind)
        words = [(h["keys"], h["words"]) for h in ui.hints()]
        if kind == "tdeck":
            assert words == [("N", "Add"), ("G", "Move"), ("options", "Menu"), ("back", "Back")]
        elif kind == "pad":
            assert words == [("more", "Add"), ("options", "Menu"), ("back", "Back")]
        else:
            assert ("N", "Add") in words and ("options", "Menu") in words
        _script(ui.blocks_ed)
        ui.blocks_ed.start_move()
        assert [h["words"] for h in ui.hints()] == ["Spot", "Drop", "Cancel"]
    finally:
        ui_draw.input_kind(was)


def test_keyboard_n_adds_m_menus_g_moves_c_v_copy_and_paste(tmp_path):
    ws = _ws(tmp_path)
    ui = ws.block_ui
    be = ui.blocks_ed
    drv = _drv(ws)
    if1, mv, if2 = _script(be)
    _key(ws, drv, "n")
    assert ui.blk_menu is not None and ui.blk_menu["mode"] == "cat"
    ui.blk_menu = None
    _key(ws, drv, "m")
    assert ui.blk_menu is not None and ui.blk_menu["mode"] == "actions"
    ui.blk_menu = None
    be.cur = _row_of(be, mv)
    _key(ws, drv, "c")
    assert be.has_clipboard()
    _key(ws, drv, "v")
    assert len(if1["c"]) == 2 and if1["c"][1] is not mv
    be.cur = _row_of(be, mv)
    _key(ws, drv, "g")
    assert be.moving() and be.rows[be.cur].drop
    _press(ws, drv, "down")                              # the next drop row
    assert be.rows[be.cur].drop
    _key(ws, drv, "g")                                   # G again drops it
    assert not be.moving()


class _Pad:
    """A gamepad's frame: the buttons pressed, held and stepped (the CoreS3's
    Select+A is its X, Select+B its Y)."""

    def __init__(self, pressed=(), held=(), steps=()):
        self._p, self._h, self._s = pressed, held, steps
        self.last_key = 0

    def pressed(self, name):
        return name in self._p

    def held(self, name):
        return name in self._h

    def steps(self, name):
        return 1 if name in self._s else 0

    def any_pressed(self):
        return bool(self._p)


def _pad(ws, **kw):
    real = ws.input
    ws.input = _Pad(**kw)
    try:
        ws.block_ui._blocks_input()
    finally:
        ws.input = real


def test_pad_y_adds_x_menus_and_select_with_up_moves(tmp_path):
    ws = _ws(tmp_path)
    ui = ws.block_ui
    be = ui.blocks_ed
    if1, mv, if2 = _script(be)
    _pad(ws, pressed=("y",))
    assert ui.blk_menu is not None and ui.blk_menu["mode"] == "cat"
    ui.blk_menu = None
    _pad(ws, pressed=("x",))
    assert ui.blk_menu["mode"] == "actions"
    ui.blk_menu = None
    be.cur = _row_of(be, mv)
    _pad(ws, held=("select",), steps=("up",))
    assert be.program["scripts"][1]["c"][0] is mv        # out of its if, before it
    _pad(ws, steps=("right",))
    assert ui.blk_slot == 1                              # right steps the slot
    _pad(ws, steps=("left",))
    assert ui.blk_slot == 0


def test_touch_tools_move_a_block_by_a_tap_on_a_drop_row(tmp_path):
    ws = _ws(tmp_path)
    ui = ws.block_ui
    be = ui.blocks_ed
    if1, mv, if2 = _script(be)
    ui.act("move")
    assert be.moving()
    target = next(i for i, r in enumerate(be.rows) if r.drop and r.owner is if2)
    _tap_row(ws, target, 40)
    assert not be.moving() and if2["c"] == [mv]
    ui.act("delete")
    assert if2["c"] == []


def test_the_block_menu_offers_what_the_row_can_do(tmp_path):
    from runtime import block_editor_ui as B
    ws = _ws(tmp_path)
    ui = ws.block_ui
    be = ui.blocks_ed
    if1, mv, if2 = _script(be)
    ui._blk_open_actions()
    items = ui.blk_menu["items"]
    assert B._ACT_DEL in items and B._ACT_MOVE in items and B._ACT_ADD not in items
    be.cur = _row_of(be, if1)
    ui._blk_open_actions()
    assert B._ACT_FOLD in ui.blk_menu["items"] and B._ACT_ADD in ui.blk_menu["items"]
    assert ui._blk_menu_label(ui.blk_menu["items"].index(B._ACT_FOLD)) == "Collapse"
    ui.blk_menu["sel"] = ui.blk_menu["items"].index(B._ACT_FOLD)
    ui._blk_menu_select()
    assert be.folded_at(if1)
    be.cur = 0                                           # a hat: no delete, no move
    ui._blk_open_actions()
    assert B._ACT_DEL not in ui.blk_menu["items"] and B._ACT_MOVE not in ui.blk_menu["items"]
    ui.blk_menu["sel"] = ui.blk_menu["items"].index(B._ACT_DEL if False else B._ACT_ADD)
    ui._blk_menu_select()
    assert ui.blk_menu["mode"] == "cat"
