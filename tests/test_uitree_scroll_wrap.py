"""A wrap= row in a titled card in a `ui.scroll` on the C engine
(tests/uitree_fixtures/uitree_scroll_wrap.py, native/moy_uitree's
`flow_row`): the card's title stands over it, and the row is ONE row of the
card however many lines it wraps to, so the card's plate is under every
line, not the first alone, and what follows stands under the card."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "uitree_fixtures"))

from runtime import ui_draw  # noqa: E402
from ws_helpers import build_ws  # noqa: E402

W = 300                                 # the chips wrap to three lines


class _Damage:
    def all(self):
        pass


@pytest.fixture(params=["built", "compiled"])
def painted(tmp_path, request, monkeypatch):
    import uitree_app
    import uitree_aot
    if request.param == "compiled":
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
        import uitree_compile as UC
        monkeypatch.setattr(uitree_aot, "BLOBS", UC.compile_modules(["uitree_scroll_wrap"]).pages)
    import uitree_scroll_wrap as F
    ws = build_ws(tmp_path)
    host = ui_draw.AppHost()
    pg = uitree_app.hosted_page(F.page, host, _Damage())
    pg.open()
    assert pg._loaded == (request.param == "compiled")
    cv, th = ws.sys_canvas, ws.theme_colors
    rect = (10, 20, W, 400)
    for _ in range(2):
        host.begin(cv, th, rect, True, elsewhere=True)
        pg.paint(0.0, cv, th, rect, True)
    keys = ["top"] + [str(k) for k in range(len(F.WORDS))] + ["after"]
    return cv, dict((k, host.box("press/" + k)) for k in keys)


def _px(cv, x, y):
    return cv._buf[2 * (y * cv.w + x)] << 8 | cv._buf[2 * (y * cv.w + x) + 1]


def test_the_cards_title_stands_over_its_row(painted):
    _cv, b = painted
    top, first = b["top"], b["0"]
    assert first[1] - (top[1] + top[3]) >= 2 * 12, "no room for the title: %r %r" % (top, first)


def test_the_card_is_under_every_line_and_what_follows_under_the_card(painted):
    """Down a column beside the chips, no edge of the card crosses between
    its first line and its last, and its bottom edge lies between the last
    line and what follows."""
    cv, b = painted
    lines = sorted({b[str(k)][1] for k in range(5)})
    assert len(lines) == 3, b
    last, after = b["4"], b["after"]
    x = max(b[str(k)][0] + b[str(k)][2] for k in range(5)) + 8
    inside = {_px(cv, x, y) for y in range(lines[0] + 4, last[1] + last[3] - 4)}
    assert len(inside) == 1, "an edge of the card crosses its lines: %r" % (inside,)
    below = [_px(cv, x, y) for y in range(last[1] + last[3], after[1])]
    assert any(p not in inside for p in below), "the card does not close under its last line"
    assert after[1] >= last[1] + last[3], b
