"""A group's gap= sets its children that far apart wherever the group stands:
uncaptioned or captioned, on a card, in a split's cell, as down a row's
column (`walk`, `moy_ui_api_gap`). The gap is an int at 1x, which the engine
multiplies by the chrome scale."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "uitree_fixtures"))

from runtime import ui_draw  # noqa: E402
from ws_helpers import build_ws  # noqa: E402

RECT = (10, 20, 300, 200)


class _Damage:
    def all(self):
        pass


def _boxes(ws, build, gap=0):
    import uitree_app
    import uitree_group_gap as F
    host = ui_draw.AppHost()
    F.GAP[0] = gap
    pg = uitree_app.hosted_page(getattr(F, build), host, _Damage())
    pg.bare = True
    pg.band = False
    pg.open()
    cv, th = ws.sys_canvas, ws.theme_colors
    for _ in range(3):
        host.begin(cv, th, RECT, False, elsewhere=True)
        pg.paint(0.0, cv, th, RECT, False)
    a, b = host.box("a"), host.box("b")
    assert a is not None and b is not None, (a, b)
    return a, b


def _apart(ws, build, gap):
    a, b = _boxes(ws, build, gap)
    return b[1] - (a[1] + a[3])


@pytest.mark.parametrize("build", ("plain", "captioned", "card", "cell"))
def test_a_groups_gap_sets_its_children_that_far_apart(build, tmp_path):
    import layout_base as lb
    ws = build_ws(tmp_path)
    near, far = _apart(ws, build, 4), _apart(ws, build, 16)
    assert far - near == 12 * lb.scale(1), (build, near, far)


def test_a_card_under_the_pages_rows_keeps_the_group_gap_above_it(tmp_path):
    """A card keeps the group gap (style.json's group `gap`, at the scale)
    above it under the page's rows, as it keeps it below; under another
    group the one gap between them is that group's."""
    import json
    import layout_base as lb
    root = Path(__file__).resolve().parent.parent
    gap = json.loads((root / "native/moy_ui/style.json").read_text())["metrics"]["group"]["gap"]
    ws = build_ws(tmp_path)

    def under(build):
        a, b = _boxes(ws, build)
        return a[1] - (b[1] + b[3])
    assert under("under_rows") == under("free") + gap * lb.scale(1)
    assert under("under_group") == gap * lb.scale(1)
