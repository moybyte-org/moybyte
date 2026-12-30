"""A notice or a notification over an app's page: it stands while the page goes on under it at a page's
own cost (`WindowedWM._banner_hole`), in every buffer a board presents in turn, and leaves nothing behind."""

import time

import pytest

from test_moyhome_living import home, until  # noqa: F401 -- a fixture


def _bufs(root, n):
    """Frames painted into `n` buffers in turn, as a board's."""
    held = [bytes(root._buf)] * n

    def drew():
        held.append(bytes(root._buf))
        root._comp.last = held[-1]
        root._buf[:] = held[-n]
        del held[:-n]
        return held[-1]
    return drew


def _outside(root, px, hole):
    """The glass's pixels but those in `hole`."""
    x, y, w, h = hole
    bw = root.w * 2
    px = bytearray(px)
    for row in range(max(0, y), min(root.h, y + h)):
        a, b = max(0, x) * 2, min(root.w, x + w) * 2
        px[row * bw + a:row * bw + b] = bytes(b - a)
    return bytes(px)


@pytest.mark.parametrize("bufs", (1, 2, 3))
@pytest.mark.parametrize("which", ("notice", "note"))
def test_a_page_goes_on_under_a_banner_and_is_whole_once_it_went(home, bufs, which):  # noqa: F811
    ws, root = home.ws, home.ws.sys_canvas
    root.RETAINED_FRAMES = bufs
    drew = _bufs(root, bufs) if bufs > 1 else lambda: bytes(root._buf)
    ws.mark_dirty()

    def frame():
        n = ws.frame_state.frames_drawn
        home.frames()
        time.sleep(0.004)
        return drew() if ws.frame_state.frames_drawn > n else None
    if which == "notice":
        ws.notices.notice("A notice", "over the page", "warn", ms=60000)
    else:
        import notifications
        notifications.NOTES._put(None, 1, "An app", None, "words", "", None, (), notifications.CRITICAL)
    rode, t, last = 0, time.time(), None
    while rode < 9 and time.time() - t < 20:
        shown = frame()
        if shown is None:
            continue
        rode += ws.wm._hole is not None
        last = shown
        if ws.wm._hole is not None:
            hole = tuple(ws.wm._hole)
            assert hole[2] < root.w and hole[3] < root.h // 6
    assert rode == 9, "the page's frames under it are whole ones"
    home.lua("LIT = 0")
    for _ in range(40):
        shown = frame()
        last = shown or last
    ws.mark_dirty()                     # the same picture drawn whole, the banner still up
    whole = frame()
    assert _outside(root, last, hole) == _outside(root, whole, hole)
    assert last != _outside(root, last, hole), "the banner stands"
    home.lua("LIT = 1")
    for _ in range(12):
        frame()
    if which == "notice":
        ws.notices.withdraw("A notice")
    else:
        notifications.NOTES.dismiss()
    home.lua("LIT = 0")
    for _ in range(40):
        last = frame() or last
    assert ws.wm._hole is None and not ws.wm.cache_sig & (256 | 2048)
    for _ in range(bufs):               # every buffer, then the page drawn whole
        ws.mark_dirty()
        assert frame() == last


def test_a_notice_whose_time_is_up_leaves_a_page_at_rest(tmp_path, monkeypatch):
    """Nothing else draws: the look that found it over owes the frame that takes it down."""
    from runtime import host_app
    from ws_helpers import build_desktop_ws, hold_ticks, no_unlock_banner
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
    assert ws.notice_up is None and bytes(drv.rgb888()) == before
