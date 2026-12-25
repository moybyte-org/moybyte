"""A host reset inside the frame its host began (a page a host opens on its
first draw, between the host's begin and the page's paint: the web console's
connection screen, the Terminal's none page) leaves that frame drawing on the
frame it began, and the context is made fresh at the host's next begin
(AppHost.reset, runtime/toolkit/ui_host.py)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "uitree_fixtures"))

from runtime import ui_draw  # noqa: E402
from ws_helpers import build_ws  # noqa: E402

RECT = (10, 20, 600, 300)
IDS = ("press/0", "press/1", "press/2")


class _Damage:
    def all(self):
        pass


def test_a_reset_inside_a_begun_frame_waits_for_the_next_begin(tmp_path):
    import uitree_app
    import uitree_sizes as F
    ws = build_ws(tmp_path)
    cv, th = ws.sys_canvas, ws.theme_colors
    host = ui_draw.AppHost()
    pg = uitree_app.hosted_page(F.page_foot, host, _Damage())
    pg.bare = True
    pg.band = False
    pg.open()
    n = (ui_draw.painted() or 0) + 1

    def frame(k, reset=False):
        ui_draw.paint_frame(n + k, False)
        host.begin(cv, th, RECT, True)
        if reset:
            host.reset()
        pg.paint(0.0, cv, th, RECT, True)
        return [host.box(i) for i in IDS]

    frame(0)
    want = frame(1)
    assert all(b is not None and b[2] > 0 and b[3] > 0 for b in want), want
    host.focus("press/2")
    assert frame(2) == want
    assert host.focused() == "press/2"

    # the frame begun before the reset draws on as it began: every stop where
    # it stood, the focus it began with still held
    assert frame(3, reset=True) == want, "the reset broke the frame it began in"
    assert host.focused() == "press/2"

    # the next begin is the fresh context's: the focus the reset forgot is gone
    assert frame(4) == want
    assert host.focused() != "press/2"
