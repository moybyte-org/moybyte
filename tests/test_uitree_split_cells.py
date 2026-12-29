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


def test_a_link_of_two_lines_has_its_height_in_a_flowing_split_and_a_shorter_column_lies_beside_it(tmp_path):
    import uitree_app
    import uitree_split_cells as F
    ws = build_ws(tmp_path)
    host = ui_draw.AppHost()
    pg = uitree_app.hosted_page(F.two_lines, host, _Damage())
    pg.open()
    for _ in range(2):
        host.begin(ws.sys_canvas, ws.theme_colors, RECT, True, elsewhere=True)
        pg.paint(0.0, ws.sys_canvas, ws.theme_colors, RECT, True)
    alone, beside, mid, low = (host.box(k) for k in ("open", "beside", "press/short", "press/low"))
    assert beside[3] == alone[3] > mid[3]
    assert abs((mid[1] + mid[3] / 2) - (beside[1] + beside[3] / 2)) <= 1, "in the middle, the split's"
    assert low[1] + low[3] == beside[1] + beside[3], "at the end, its own"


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
    # a press lands where the strip shows, in the strip's own coordinates
    assert pg._canvas_under(RECT[0] + 5, top - 5) is None
    pg.point(RECT[0] + 5, top + 5, True)
    frame()
    assert F.s.log == "up s0 35", F.s.log


def test_a_switch_as_a_cell_hides_its_hidden_node_and_no_case_takes_anothers_scroll(tmp_path):
    import uitree_app
    import uitree_split_cells as F
    ws = build_ws(tmp_path)
    host = ui_draw.AppHost()
    pg = uitree_app.hosted_page(F.cases, host, _Damage())
    pg.open()
    cv, th = ws.sys_canvas, ws.theme_colors

    def frame(away=False):
        host.begin(cv, th, RECT, True, elsewhere=away)
        pg.paint(0.0, cv, th, RECT, True)

    def top():
        """The first button of the shown column in view."""
        ids = [k for k in pg.stop_kinds() if k[:7] in ("press/a", "press/b")]
        return min((b[1], k) for k, b in ((k, host.box(k)) for k in ids) if b is not None and b[1] >= RECT[1] + 40)[1]

    def turn(to, away=True):
        """The keys elsewhere, so no focus scrolls a column, but for "foot"."""
        pg.run_action(pg.actions["turn"], (to,), "the test")
        for _ in range(3):
            frame(away)
    frame()
    assert "press/hid" not in pg.stop_kinds()
    turn("foot", away=False)
    assert top() != "press/a0"
    turn("b")
    assert "press/hid" in pg.stop_kinds()
    assert top() == "press/b0", "the other case starts at its top"
