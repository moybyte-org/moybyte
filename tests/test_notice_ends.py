"""A notice (runtime/shell/console_notices.py) goes when its time is up, whatever else draws."""

from runtime import host_app
from pictures import apart
from ws_helpers import build_desktop_ws, hold_ticks, no_unlock_banner


def test_a_notice_whose_time_is_up_leaves_a_page_at_rest(tmp_path, monkeypatch):
    """Nothing else draws: the look that found it over owes the frame that takes it down."""
    ws = no_unlock_banner(build_desktop_ws(tmp_path))
    drv, now = host_app.ConsoleDriver(ws), [1000]
    hold_ticks(monkeypatch, now)

    def frames(n):
        for _ in range(n):
            now[0] += 33
            drv.frame(1 / 30)
    ws.spine.open_app(ws.app("files"))
    frames(60)
    before = bytes(drv.rgb888())
    ws.notices.notice("A notice", "over the page", "warn", ms=300)
    frames(4)
    assert bytes(drv.rgb888()) != before
    frames(20)
    assert ws.notice_up is None and not apart(bytes(drv.rgb888()), before, ws.sys_canvas.w)
