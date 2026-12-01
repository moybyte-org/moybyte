"""The Map tab's selection flipped across, flipped over and rotated (GitLab #12).

The Art tab's three transforms (`PaintEditor.flip_h/flip_v/rotate`) over map
cells: the same bodies, one undo step each, and the Art tab's rule that a
selection that is not square does not rotate. A tile is a whole cell, so a
flip moves cells and never mirrors a tile's pixels. Two layers, as
test_map_region_v91.py: the MapEditor verbs, and the page's buttons and keys
through the shared console.
"""

from test_map_region_v91 import _cell_px, _me, _open_map, _put


def _grid(me, x0, y0, x1, y1):
    """The tile ids of a rect, row by row."""
    tm = me.tilemap
    return [[tm.mget(x, y) for x in range(x0, x1 + 1)] for y in range(y0, y1 + 1)]


def _seed(me, x0, y0, rows):
    """Lay `rows` of tile ids (-1 empty) with its top-left at (x0, y0), one step."""
    me.begin_edit()
    for dy, row in enumerate(rows):
        for dx, t in enumerate(row):
            me._set(x0 + dx, y0 + dy, t)
    me.end_edit()


# -- core: MapEditor's flip / rotate ------------------------------------------

def test_flip_h_moves_the_selections_cells_across():
    me = _me()
    _seed(me, 2, 3, [[1, 2, 3], [4, -1, 6]])
    _put(me, 1, 3, 9)                    # just outside the selection: untouched
    me.set_selection(2, 3, 4, 4)
    assert me.flip_h() is True
    assert _grid(me, 2, 3, 4, 4) == [[3, 2, 1], [6, -1, 4]]
    assert me.tilemap.mget(1, 3) == 9
    assert me.sel == (2, 3, 4, 4)        # the selection stays where it was


def test_flip_v_moves_the_selections_cells_over():
    me = _me()
    _seed(me, 0, 0, [[1, 2], [3, 4], [5, 6]])
    me.set_selection(0, 0, 1, 2)
    assert me.flip_v() is True
    assert _grid(me, 0, 0, 1, 2) == [[5, 6], [3, 4], [1, 2]]


def test_rotate_turns_a_square_selection_clockwise():
    me = _me()
    _seed(me, 1, 1, [[1, 2, 3], [4, 5, 6], [7, 8, -1]])
    me.set_selection(1, 1, 3, 3)
    assert me.rotate() is True
    assert _grid(me, 1, 1, 3, 3) == [[7, 4, 1], [8, 5, 2], [-1, 6, 3]]


def test_rotate_refuses_a_selection_that_is_not_square():
    me = _me()
    _seed(me, 0, 0, [[1, 2, 3], [4, 5, 6]])
    me.set_selection(0, 0, 2, 1)
    steps = len(me._undo)
    assert me.rotate() is False          # PaintEditor.rotate's rule
    assert _grid(me, 0, 0, 2, 1) == [[1, 2, 3], [4, 5, 6]]
    assert len(me._undo) == steps        # nothing recorded


def test_the_transforms_need_a_selection():
    me = _me()
    _seed(me, 0, 0, [[1, 2]])
    steps = len(me._undo)
    assert me.flip_h() is False and me.flip_v() is False and me.rotate() is False
    assert _grid(me, 0, 0, 1, 0) == [[1, 2]]
    assert len(me._undo) == steps


def test_each_transform_is_one_undo_step_and_redoes():
    me = _me()
    rows = [[1, 2], [3, 4]]
    _seed(me, 4, 4, rows)
    me.set_selection(4, 4, 5, 5)
    for verb, after in ((me.flip_h, [[2, 1], [4, 3]]), (me.flip_v, [[3, 4], [1, 2]]),
                        (me.rotate, [[3, 1], [4, 2]])):
        steps = len(me._undo)
        assert verb() is True
        assert len(me._undo) == steps + 1
        assert _grid(me, 4, 4, 5, 5) == after
        me.undo()
        assert _grid(me, 4, 4, 5, 5) == rows
        me.redo()
        assert _grid(me, 4, 4, 5, 5) == after
        me.undo()


def test_a_transform_that_changes_nothing_records_nothing():
    me = _me()
    _seed(me, 0, 0, [[5, 5]])
    me.set_selection(0, 0, 1, 0)
    steps = len(me._undo)
    me.flip_h()
    assert len(me._undo) == steps


def test_flip_h_moves_cells_and_leaves_the_sheets_pixels_alone():
    me = _me()
    sheet = me.sheet
    ox, oy = sheet.tile_origin(3)
    sheet.pset(ox, oy, 7)                # tile 3's top-left pixel
    _seed(me, 0, 0, [[3, -1]])
    me.set_selection(0, 0, 1, 0)
    me.flip_h()
    assert _grid(me, 0, 0, 1, 0) == [[-1, 3]]
    assert sheet.pget(ox, oy) == 7 and sheet.pget(ox + 7, oy) == 0


# -- UI: the page's buttons and the Art tab's keys ----------------------------

def _tap(drv, ws, key):
    x, y, w, h = ws.map_ui.rect_of(key)
    drv.touch(x + w // 2, y + h // 2)
    drv.frame(1 / 30)
    drv.touch_up()
    drv.frame(1 / 30)


def _select_mode(ws, drv, rows):
    me = ws.map_ui.mapedit
    _seed(me, 0, 0, rows)
    ws.map_ui.map_tool = "select"
    me.set_selection(0, 0, len(rows[0]) - 1, len(rows) - 1)
    ws.mark_dirty()
    drv.frame(1 / 30)
    return me


def test_ui_the_select_columns_buttons_flip_and_rotate(tmp_path):
    ws, drv = _open_map(tmp_path)
    if ws.map_ui.mapedit is None:
        return
    me = _select_mode(ws, drv, [[1, 2], [3, 4]])
    _tap(drv, ws, "fliph")
    assert _grid(me, 0, 0, 1, 1) == [[2, 1], [4, 3]]
    _tap(drv, ws, "flipv")
    assert _grid(me, 0, 0, 1, 1) == [[4, 3], [2, 1]]
    _tap(drv, ws, "rot")
    assert _grid(me, 0, 0, 1, 1) == [[2, 4], [1, 3]]


def test_ui_f_v_and_r_flip_and_rotate_the_selection(tmp_path):
    ws, drv = _open_map(tmp_path)
    if ws.map_ui.mapedit is None:
        return
    me = _select_mode(ws, drv, [[1, 2], [3, 4]])
    drv.type_char(ord("f"))
    drv.frame(1 / 30)
    assert _grid(me, 0, 0, 1, 1) == [[2, 1], [4, 3]]
    drv.type_char(ord("V"))
    drv.frame(1 / 30)
    assert _grid(me, 0, 0, 1, 1) == [[4, 3], [2, 1]]
    drv.type_char(ord("r"))
    drv.frame(1 / 30)
    assert _grid(me, 0, 0, 1, 1) == [[2, 4], [1, 3]]


def test_ui_r_on_a_selection_that_is_not_square_says_why(tmp_path):
    ws, drv = _open_map(tmp_path)
    if ws.map_ui.mapedit is None:
        return
    me = _select_mode(ws, drv, [[1, 2, 3]])
    drv.type_char(ord("r"))
    drv.frame(1 / 30)
    assert _grid(me, 0, 0, 2, 0) == [[1, 2, 3]]
    assert ws.map_ui._note == "Rotate needs a square"
    assert ws.map_ui.rect_of("note_row") is not None
    tx, ty = _cell_px(ws, 6, 6)          # the next press puts the note away
    drv.touch(tx, ty)
    drv.frame(1 / 30)
    drv.touch_up()
    drv.frame(1 / 30)
    assert ws.map_ui._note == ""
