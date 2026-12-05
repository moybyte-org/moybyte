"""`ui.row(wrap=True)` on a placed page (native/moy_uitree's `stack` and
`row_cells`, tests/uitree_fixtures/uitree_placed_wrap.py): where its cells
do not fit across, the ones that do not start a line under them at the
row's start, each line a row tall, and the stack gives the row its lines'
height, so what follows it stands under its last line."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "uitree_fixtures"))

import ui_draw  # noqa: E402

KEYS = ["say/" + v for v in ("undo", "redo", "copy", "cut", "paste", "run")]


def _place(w):
    import uitree_c
    import uitree_placed_wrap as F
    e = uitree_c.CEditorPage(F.build, ui_draw.AppHost(), type("D", (), {"all": lambda self: None})())
    e.open()
    e.fs = 1
    e.place((10, 20, w, 200), desk=False)
    return [e.rect_of(k) for k in KEYS], e.rect_of("body"), e.rect_of("foot")


def test_cells_that_fit_stand_on_one_line():
    boxes, _, _ = _place(400)
    assert all(b is not None for b in boxes), boxes
    assert len({b[1] for b in boxes}) == 1, boxes


def test_a_cell_that_does_not_fit_starts_a_line_under_them():
    wide, body_w, foot_w = _place(400)
    room = wide[2][0] + wide[2][2] - 10 + 2        # three across
    boxes, body, foot = _place(room)
    lines = sorted({b[1] for b in boxes})
    assert len(lines) == 2, boxes
    assert [b[1] for b in boxes] == [lines[0]] * 3 + [lines[1]] * 3, boxes
    assert boxes[3][0] == boxes[0][0], "the new line starts at the row's start: %r" % (boxes,)
    assert all(b[0] + b[2] <= 10 + room for b in boxes), "no cell past the row: %r" % (boxes,)
    pitch = lines[1] - lines[0]
    assert pitch >= boxes[0][3], boxes
    assert foot[1] >= boxes[-1][1] + boxes[-1][3], "the foot stands under the last line: %r %r" % (foot, boxes)
    assert body[3] == body_w[3] - pitch, "the fill gives the second line its height: %r %r" % (body, body_w)
