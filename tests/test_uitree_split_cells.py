"""A split row's cells on the C engine (tests/uitree_fixtures/uitree_split_cells.py,
native/moy_uitree's `flow_split` and `draw_split`): three `1*` cells with
gaps between them are equally wide, flowing in a scroll or placed, and the
last ends where the split's room ends, not short of it by the gaps."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "uitree_fixtures"))

from runtime import ui_draw  # noqa: E402
from ws_helpers import build_ws  # noqa: E402

RECT = (10, 20, 301, 200)


class _Damage:
    def all(self):
        pass


@pytest.fixture(params=[(how, page) for how in ("built", "compiled") for page in ("flowing", "placed")],
                ids=lambda p: "%s-%s" % p)
def cells(tmp_path, request, monkeypatch):
    import uitree_app
    import uitree_aot
    how, page = request.param
    if how == "compiled":
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
        import uitree_compile as UC
        monkeypatch.setattr(uitree_aot, "BLOBS", UC.compile_modules(["uitree_split_cells"]).pages)
    import uitree_split_cells as F
    ws = build_ws(tmp_path)
    host = ui_draw.AppHost()
    pg = uitree_app.hosted_page(getattr(F, page), host, _Damage())
    pg.open()
    assert pg._loaded == (how == "compiled")
    cv, th = ws.sys_canvas, ws.theme_colors
    for _ in range(2):
        host.begin(cv, th, RECT, True, elsewhere=True)
        pg.paint(0.0, cv, th, RECT, True)
    return [host.box("press/%d" % k) for k in range(3)]


def test_the_cells_of_a_split_are_equally_wide(cells):
    ws = [b[2] for b in cells]
    assert max(ws) - min(ws) <= 1, cells


def test_the_last_cell_takes_the_rest_of_the_room_not_less(cells):
    first, last = cells[0], cells[2]
    gap = cells[1][0] - (first[0] + first[2])
    assert last[0] + last[2] - first[0] >= 3 * first[2] + 2 * gap - 1, cells


def test_a_switch_s_one_node_is_the_cell_and_a_cell_s_canvases_keep_to_its_view(tmp_path):
    """The shown case's split fills the switch's cell; a canvas a list in a
    cell scrolls half out is clipped to what the cell shows of it."""
    import uitree_app
    import uitree_split_cells as F
    ws = build_ws(tmp_path)
    host = ui_draw.AppHost()
    pg = uitree_app.hosted_page(F.switched, host, _Damage())
    pg.open()
    cv, th = ws.sys_canvas, ws.theme_colors

    def frame():
        F.SEEN.clear()
        host.begin(cv, th, RECT, True, elsewhere=True)
        pg.paint(0.0, cv, th, RECT, True)
    frame()
    assert host.box("press/0") == (RECT[0], RECT[1], 150, 40)
    host.scroll_to("split split#0 1", 30)
    frame()
    top, foot = RECT[1] + 40, RECT[1] + RECT[3]
    assert F.SEEN and any(row[1] < top for row in F.SEEN), F.SEEN
    assert all(row[3] >= top and row[4] <= foot for row in F.SEEN), F.SEEN
