"""A page's drawing context is made at the first thing asked of its host
(runtime/toolkit/ui_host.py, AppHost's ITS CONTEXT), so a start makes the ones
of what it shows; a page refused its own draws on one of two spares."""

import pytest

from runtime import ui_draw, ui_host
from runtime.host_canvas import make_system_canvas
from ws_helpers import build_desktop_ws, build_ws, make_drv, open_cart

DT = 1 / 30


@pytest.fixture
def made(monkeypatch):
    """The contexts made, a refusal while `made.none` stands."""
    class Made(list):
        none = False
    out = Made()
    real = ui_host.ui_context

    def context():
        if out.none:
            raise MemoryError("moy_mem.buf(%d): no room" % ui_draw.UI_SIZE)
        out.append(real())
        return out[-1]
    monkeypatch.setattr(ui_host, "ui_context", context)
    for s in ui_host._SPARES:
        s[1] = 0
    return out


@pytest.mark.parametrize("desk", [True, False])
def test_a_start_makes_the_contexts_of_what_it_shows(tmp_path, made, desk):
    ws = build_desktop_ws(tmp_path) if desk else build_ws(tmp_path, sys_size=(320, 240))
    drv = make_drv(ws)
    assert made == []
    for _ in range(20):
        drv.frame(DT)
    assert len(made) <= 2


CV = make_system_canvas(320, 240)
TH = {}


def _frame(h, n=4):
    """A frame of `n` buttons on host `h`: the one that acted, or None."""
    h.begin(CV, None, None)
    look = ui_draw.UI_TARGET[2]
    hit = None
    for i in range(n):
        if ui_draw._C.api_button(h.ctx, CV, look, "b%d" % i, 0, None):
            hit = i
    h.end()
    return hit


def _tap(h, others, i):
    """A tap on button `i` of `h`, a frame of `others` before each of its own."""
    b = ui_draw._C.api_stop_box(h.ctx, i)
    h.point(b[0] + 3, b[1] + 3, True)
    got = []
    for _ in range(3):
        for o in others:
            _frame(o)
        got.append(_frame(h))
    return [g for g in got if g is not None]


def test_two_pages_refused_at_once_both_take_their_taps(made):
    made.none = True
    a, b = ui_host.AppHost(), ui_host.AppHost()
    for _ in range(3):
        _frame(a), _frame(b)
    assert {id(a.ctx), id(b.ctx)} == {id(s[0]) for s in ui_host._SPARES}
    assert _tap(b, [a], 2) == [2]
    assert _tap(a, [b], 1) == [1]


def test_a_third_takes_the_spare_used_longest_ago(made):
    made.none = True
    a, b, c = (ui_host.AppHost() for _ in range(3))
    _frame(a), _frame(b), _frame(a)
    was = b.ctx
    _frame(c)
    assert c.ctx is was and a.ctx is not was
    _frame(b)                           # b begins again: a's now, and draws
    assert b.ctx is not was
    assert _tap(c, [], 3) == [3]


def test_a_page_opened_again_asks_for_its_own(made):
    made.none = True
    a = ui_host.AppHost()
    _frame(a)
    made.none = False
    _frame(a)
    assert made == []                   # open, it stays where it is
    a.reset()
    _frame(a)
    assert made == [a.ctx] and all(a.ctx is not s[0] for s in ui_host._SPARES)
    own = a.ctx
    a.renew("files")
    _frame(a)
    assert a.ctx is own and len(made) == 1


def test_a_host_never_asked_makes_none(made):
    h = ui_host.AppHost()
    h.reset()
    h.renew("files")
    assert made == []
    assert not hasattr(h, "nothing") and getattr(h, "nothing", 5) == 5


@pytest.mark.parametrize("what", ["pause", "confirm", "menu", "about"])
def test_what_opens_over_a_program_that_holds_the_memory(tmp_path, made, what):
    ws = build_ws(tmp_path, sys_size=(320, 240))
    drv = make_drv(ws)
    open_cart(ws, "Star Catcher")
    for _ in range(10):
        drv.frame(DT)
    made.none = True
    before = bytes(memoryview(ws.sys_canvas._buf).cast("B"))
    if what == "pause":
        ws.pause.show()
    elif what == "confirm":
        assert ws.confirm.ask(ws.cart)
    elif what == "menu":
        ws.toggle_sysmenu()
    else:
        ws.about = True
    for _ in range(6):
        drv.frame(DT)
    assert bytes(memoryview(ws.sys_canvas._buf).cast("B")) != before
    assert any(s[1] for s in ui_host._SPARES), "it draws on a spare"


@pytest.mark.parametrize("desk", [True, False])
def test_the_editor_left_gives_its_pages_contexts_back(tmp_path, monkeypatch, desk):
    """None of them outlives the visit, however many workspaces were looked
    at, and the next visit's pages draw as the first one's did."""
    from runtime.moy_mem import free
    live = []
    real = ui_host.ui_context
    monkeypatch.setattr(ui_host, "ui_context", lambda: live.append(real()) or live[-1])
    monkeypatch.setattr(ui_host._mem, "free", lambda c: (
        live.__setitem__(slice(None), [x for x in live if x is not c]), free(c)))
    ws = build_desktop_ws(tmp_path) if desk else build_ws(tmp_path, sys_size=(320, 240))
    drv = make_drv(ws)
    frames = lambda: [drv.frame(DT) for _ in range(4)]
    cart = next(c for c in ws.carts.all if c["title"] == "Star Catcher")
    shown = []
    for visit in range(2):
        frames()
        held = len(live)
        ws.open_in_editor(cart)
        for tab in ("blocks", "code", "paint", "map", "scene", "music", "cards"):
            ws.editor_app.set_tab(tab)
            frames()
        assert len(live) >= held + 7
        ws.mark_dirty()
        frames()
        shown.append(bytes(memoryview(ws.sys_canvas._buf).cast("B")))
        ws.home.go_home()
        frames()
        assert len(live) == held
    assert shown[0] == shown[1]


@pytest.mark.parametrize("desk", [True, False])
def test_the_drifts_start_has_every_standing_pages_context(tmp_path, made, monkeypatch, desk):
    """tools/perf_pass.py's PAGES names each host a start makes: a session
    that opens one then ends with no block its start lacked."""
    import os
    import sys
    monkeypatch.syspath_prepend(os.path.join(os.path.dirname(__file__), "..", "tools"))
    import perf_pass
    hosts = []
    real = ui_host.AppHost.__init__

    def init(self, *a, **k):
        hosts.append(self)
        real(self, *a, **k)
    monkeypatch.setattr(ui_host.AppHost, "__init__", init)
    ws = build_desktop_ws(tmp_path) if desk else build_ws(tmp_path, sys_size=(320, 240))
    drv = make_drv(ws)
    for _ in range(20):
        drv.frame(DT)
    exec(perf_pass.PAGES, {"ws": ws})
    assert len(hosts) >= 9 and [h.app for h in hosts if not h._made] == []
