"""The Blocks editor's seven gaps after its v4 redesign, each built through
the toolkit: the outline's flat peek, the value card's number pad, the
edited row kept in view over it, the desk's drag grip, the objects' icons
on their tabs, the add's scope chip and Cancel in the hint band."""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from runtime import blocks  # noqa: E402
from test_blocks_v4 import _ws, _frames, _row_of, _on_slot, _script  # noqa: E402

mk = blocks.make_block


def _long(be, n=14):
    """on_update with `n` move blocks, the cursor on the first."""
    be.cur = 1
    first = None
    for i in range(n):
        b = be.insert_block("move_actor_by", {"dx": i, "dy": 0})
        first = first or b
    be.cur = _row_of(be, first)
    return first


# -- 1: the outline's rows run flat to its edge, the next one peeking in -------

def test_the_outline_cut_at_its_foot_draws_no_fade(tmp_path):
    import moy_ui
    ws = _ws(tmp_path)
    ui = ws.block_ui
    _long(ui.blocks_ed)
    _frames(ws)
    x, y, w, h = ui.page().rect_of("lines")
    assert len(ui.blocks_ed.rows) * ui.row_h() > h      # the rows run on past its foot
    moy_ui.api_fades(True)
    _frames(ws, 1)
    assert moy_ui.api_fades(False) == 0


# -- 6: the add's scope is a menu button, its chevron after its words ----------

def _px(cv, x, y):
    i = 2 * (y * cv.w + x)
    return cv._buf[i] << 8 | cv._buf[i + 1]


def _ink_cols(cv, box):
    """The columns inside `box` on canvas `cv` that hold a pixel other than
    its plate, as (first, last + 1), and the box's rows of pixels."""
    x, y, w, h = box
    ground = _px(cv, x + w // 8, y + h // 2)            # the plate, clear of its words
    rows = [[_px(cv, x + i, y + j) for i in range(w)] for j in range(h)]
    cols = [i for i in range(6, w - 6) if any(rows[j][i] != ground for j in range(4, h - 4))]
    return cols[0], cols[-1] + 1, rows


def test_a_menu_buttons_chevron_stands_after_its_label(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parent / "uitree_fixtures"))
    import uitree_app
    import uitree_menu_button as F
    from runtime import ui_draw
    from ws_helpers import build_ws

    class _Damage:
        def all(self):
            pass

    ws = build_ws(tmp_path)
    cv, th = ws.sys_canvas, ws.theme_colors
    host = ui_draw.AppHost()
    pg = uitree_app.hosted_page(F.page, host, _Damage())
    pg.open()
    rect = (0, 0, cv.w, cv.h)
    for _ in range(2):
        host.begin(cv, th, rect, False)
        pg.paint(0.0, cv, th, rect, False)
    menu, plain = host.box("menu"), host.box("plain")
    assert menu[2] == plain[2]                          # as wide: the chevron in the icon's room
    m0, m1, mrows = _ink_cols(cv, menu)
    p0, p1, prows = _ink_cols(cv, plain)
    # the plain button's ink starts with the chevron; the menu button's shows it in its
    # right half, past its words
    chev = [[r[i] for r in prows] for i in range(p0, p0 + 3)]
    cols = [[r[i] for r in mrows] for i in range(menu[2])]
    at = [i for i in range(m0, m1 - 2) if cols[i:i + 3] == chev]
    assert at and at[0] > (m0 + m1) // 2, (at, m0, m1)


# -- 3: the edited row stays in view over the value card ------------------------

@pytest.mark.parametrize("desk", (False, True))
def test_the_edited_row_stays_in_view_over_its_value_card(tmp_path, desk):
    ws = _ws(tmp_path, desk)
    ui = ws.block_ui
    be = ui.blocks_ed
    _long(be, 24)
    _frames(ws)
    lx, ly, lw, lh = ui.page().rect_of("lines")
    rh = ui.row_h()
    # the cursor on the last row the outline shows whole, near its foot
    shown = lh // rh
    be.cur = shown - 1
    ui.blk_slot = 0
    _frames(ws)
    ui._blk_a()
    _frames(ws)
    assert ui.s.valuing
    lx, ly, lw, lh = ui.page().rect_of("lines")
    card_y = ui._host.box("val")[1]
    x, y, w, h = ui._cur_at
    assert ly + lh <= card_y                    # the outline gave the card its room
    assert ly <= y and y + h <= ly + lh, ((x, y, w, h), (ly, lh))     # and the row shows whole


# -- 7: no Back inside the card: Cancel lives in the hint band -----------------

@pytest.mark.parametrize("kind", ("touch", "pad", "tdeck"))
def test_a_value_cards_cancel_is_the_hint_bands_on_every_input(tmp_path, kind):
    from runtime import ui_draw, host_app
    ws = _ws(tmp_path)
    ws.use_inputs([("pad", "pad"), ("touch", "touch")])
    ui = ws.block_ui
    ui_draw.input_kind(kind)
    be = ui.blocks_ed
    be.cur = 0
    blk = be.insert_block("move_actor_by", {"dx": 3, "dy": 0})
    ui.blk_slot = 0
    _frames(ws)
    ui._blk_a()
    _frames(ws)
    assert ui.s.valuing and ui.page().derived("carded")
    keys = "Mic backspace" if kind == "tdeck" else "back"
    assert [(h["keys"], h["words"]) for h in ui.hints()] == [(keys, "Cancel")]
    drv = host_app.ConsoleDriver(ws)
    if kind == "touch":
        x, y, w, h = ui._host.box("val_back")    # the band's place: a Cancel button
        lx, ly, lw, lh = ui.page().rect_of("lines")
        assert y > ly + lh and y + h <= ws.sys_canvas.h
        drv.touch(x + w // 2, y + h // 2)
        drv.frame(1 / 30)
        drv.touch_up()
    else:
        drv.press("b")
    drv.frame(1 / 30)
    drv.frame(1 / 30)
    assert ui.blk_val is None and not ui.s.valuing and blk["p"]["dx"] == 3


# -- 2: the value card's own number pad, its variables and Use a block kept ----

def test_the_value_card_holds_a_number_pad_beside_its_variables(tmp_path):
    from runtime.editors import editor_blocks
    ws = _ws(tmp_path)
    ui = ws.block_ui
    be = ui.blocks_ed
    be.add_var("score")
    be.cur = 0
    be.insert_block("set_var", {"var": "score", "value": 3})
    ui.blk_slot = [s["name"] for s in be.slots(be.rows[be.cur].block)].index("value")
    _frames(ws)
    ui._blk_a()
    _frames(ws)
    boxes = [ui._host.box("val_key/" + k) for k in editor_blocks.PAD]
    assert all(boxes) and len({b[1] for b in boxes}) == 2          # two rows of six
    assert [r.name for r in ui.s.val_vars] == ["score"] and ui._host.box("val_block")
    assert not ws.osk.shown



# -- 5: each object's tab carries its sprite before its name -------------------

def test_each_objects_tab_shows_its_sprite_before_its_name(tmp_path):
    """Coin Quest's player and coin each carry their scene sprite on their
    tab, drawn by the engine in the tab's icon box (`icons=` over a
    `row_of`), which moves their names right; the Stage has none."""
    from runtime import host_app
    from test_editor_desk import _tap
    from runtime.editors import editor_blocks as EB
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True)
    ws.home.open_desk()
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Coin Quest"))
    drv = host_app.ConsoleDriver(ws)
    _tap(drv, ord("2"), 1)                              # Blocks
    ui = ws.block_ui
    for _ in range(6):                                  # the console steps the owed sprites
        ws.mark_dirty()
        drv.frame(1 / 30)
    assert not ui.view_owed
    objs = [(r.name, r.icon) for r in ui.s.objs]
    assert objs[0] == ("Stage", "")
    assert ("player", "own:obj:player") in objs and ("coin", "own:obj:coin") in objs
    cv = ws.sys_canvas

    def drop(keys):
        for k in keys:
            EB.ui.pictures.drop(k)

    with_icons = bytes(cv._buf)
    ui.page().run(drop, ("obj:player", "obj:coin"), action="t")     # the sprites gone, their room kept
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(1 / 30)
    bare = bytes(cv._buf)

    lay = ui._tile_render(ws.run.project.sheet, ui._tag_tile("player"))(16, 16)
    sprite = {lay._buf[i] << 8 | lay._buf[i + 1] for i in range(0, len(lay._buf), 2)} - {0xF81F}
    moved = [with_icons[i] << 8 | with_icons[i + 1] for i in range(0, len(bare), 2)
             if with_icons[i:i + 2] != bare[i:i + 2]]
    assert sum(1 for p in moved if p in sprite) >= 16   # the player's pixels, only with icons
    # a desk whose Scene pane never built its editor reads the cart's scene as saved
    ws.scene_ui.reset()
    ui._made[0] = None
    ws.mark_dirty()
    drv.frame(1 / 30)
    assert ("player", "own:obj:player") in [(r.name, r.icon) for r in ui.s.objs]


# -- 4: a desk row's drag grip carries its block to a drop row ------------------

def _coin_quest(tmp_path, desk):
    from runtime import host_app
    from test_editor_desk import _tap
    root = str(tmp_path / "carts")
    if desk:
        ws = host_app.build_workstation(root, sys_size=(1024, 600), panel_diagonal_in=7.0,
                                        font_scale=1, windowed=True)
        ws.home.open_desk()
    else:
        ws = host_app.build_workstation(root, sys_size=(320, 240))
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Coin Quest"))
    drv = host_app.ConsoleDriver(ws)
    if desk:
        _tap(drv, ord("2"), 1)                          # Blocks
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(1 / 30)
    return ws, drv


def _on_glass(ws, r):
    """Page rect `r` of the desk's Blocks pane on the glass: the pane's body
    is where its page's coordinates start."""
    d = ws.editor_desk
    body = next(d._body(pr, d._unit(), pane) for _n, pane, pr in d._shown_panes()
                if d.tab_of(pane) == "blocks")
    return r[0] + body[0], r[1] + body[1], r[2], r[3]


def _grip_at(ws, i):
    ui = ws.block_ui
    x, y, w, h = _on_glass(ws, ui.page().rect_of("%d/line" % i))
    return x + w - 8 * ui.block_layout.fs - ui._grip_w() // 2, y + h // 2


def test_a_desk_rows_grip_drags_its_block_to_a_drop_row(tmp_path):
    ws, drv = _coin_quest(tmp_path, True)
    ui = ws.block_ui
    be = ui.blocks_ed
    rows = be.rows
    i = next(k for k in range(len(rows)) if be.movable(rows[k]) and ui.page().rect_of("%d/line" % k))
    blk = rows[i].block
    gx, gy = _grip_at(ws, i)
    drv.touch(gx, gy)
    drv.frame(1 / 30)
    assert be.moving() and ui._gripping
    # carried down past four rows: the cursor on the drop row nearest the pointer
    far = next(k for k in range(len(be.rows) - 1, i, -1) if ui.page().rect_of("%d/line" % k))
    _x, fy = _grip_at(ws, far)
    drv.touch(gx, fy)
    drv.frame(1 / 30)
    assert be.rows[be.cur].drop
    drv.touch_up()
    drv.frame(1 / 30)
    assert not be.moving() and not ui._gripping
    assert ui.blk_status == "MOVED"
    at = next(k for k in range(len(be.rows)) if be.rows[k].block is blk)
    assert at > i


def test_a_press_off_the_grip_or_off_a_desk_is_the_pages(tmp_path):
    """The row's body is a tap as before (it selects), and a handheld's
    rows carry no grip: its end takes no move."""
    ws, drv = _coin_quest(tmp_path, True)
    ui = ws.block_ui
    be = ui.blocks_ed
    i = next(k for k in range(len(be.rows)) if be.movable(be.rows[k]) and k != be.cur
             and ui.page().rect_of("%d/line" % k))
    r = _on_glass(ws, ui.page().rect_of("%d/line" % i))
    drv.touch(r[0] + r[2] // 3, r[1] + r[3] // 2)
    drv.frame(1 / 30)
    drv.touch_up()
    drv.frame(1 / 30)
    assert not be.moving() and be.cur == i
    ws, drv = _coin_quest(tmp_path / "hh", False)
    assert ws.block_ui._grip_w() == 0


# -- 2: the card's field opens on the slot's number, picked whole ---------------

def test_the_value_cards_field_holds_the_number_at_its_end_picked(tmp_path):
    """The field shows the slot's number at its box's end (a number field's
    text stands there), drawn selected: a digit replaces it, the sign and
    less or more act on it, a rub-out clears it."""
    ws = _ws(tmp_path)
    ui = ws.block_ui
    _on_slot(ws, "move_actor_by", "dx", {"dx": -2, "dy": 0})
    ui._blk_a()
    _frames(ws)
    assert ui.s.val == "-2" and ui.s.val_fresh
    cv = ws.sys_canvas
    box = ui._host.box("val")
    picked = [[_px(cv, box[0] + i, box[1] + j) for i in range(box[2])] for j in range(box[3])]
    mid = picked[box[3] // 2]
    edge = [i for i in range(len(mid)) if mid[i] != mid[0]]
    inner = [i for i in edge if edge[0] < i < edge[-1]]       # inside the field's border
    assert inner and inner[0] > (edge[0] + edge[-1]) // 2     # the number at the box's end
    ui.val("key", "5")
    _frames(ws)
    assert ui.s.val == "5" and not ui.s.val_fresh     # the digit replaced it
    plain = [[_px(cv, box[0] + i, box[1] + j) for i in range(box[2])] for j in range(box[3])]
    # the picked number stood on the selection's ground, which the typed one has not
    assert {p for r in picked for p in r} - {p for r in plain for p in r}
    for verb, arg, want in (("key", "\u00b1", "2"), ("bump", 1, "-1"), ("key", "\b", ""),
                            ("key", ".", ".")):
        ui.val("cancel", None)
        ui._blk_a()
        _frames(ws)
        assert ui.s.val_fresh
        ui.val(verb, arg)
        assert ui.blk_val["text"] == want and not ui.blk_val["fresh"], (verb, arg)
        if want:
            ui.val("cancel", None)
            _frames(ws)


# -- the browse band: a chord pad names one chord at most -----------------------

def test_a_chord_pads_band_names_as_verb_and_one_chord(tmp_path):
    """Where the pad reaches the menu and Add only by Select chords (the
    CoreS3), the band names A's verb on the cursor's row, Menu's chord and
    Back: never two chords. A pad with X and Y keeps Y Add and X Menu."""
    from runtime import ui_draw
    ws = _ws(tmp_path)
    ui = ws.block_ui
    be = ui.blocks_ed
    if1, mv, if2 = _script(be)
    ui_draw.input_kind("pad")
    try:
        _frames(ws)
        assert [(h["keys"], h["words"]) for h in ui.hints()] == \
            [("more", "Add"), ("options", "Menu"), ("back", "Back")]
        ui_draw.menu_twin(True)
        _frames(ws)
        assert [(h["keys"], h["words"]) for h in ui.hints()] == \
            [("confirm", "Edit"), ("options", "Menu"), ("back", "Back")]
        be.cur = next(k for k in range(len(be.rows)) if be.rows[k].kind == "insert")
        _frames(ws)
        assert [(h["keys"], h["words"]) for h in ui.hints()][0] == ("confirm", "Add")
        assert [r.words for r in ui.s.hints] == ["Add", "Menu", "Back"]      # the page's band
    finally:
        ui_draw.menu_twin(False)
        ui_draw.input_kind("keys")
