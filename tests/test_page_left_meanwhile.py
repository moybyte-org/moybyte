"""A page left while something of its is still under way: a scan, a copying, a
download, pictures being drawn, a question, a typed word or the keyboard over
it, a drag, a new theme or text size set from the page itself, a game's own
page under the pause card. Its store has gone (`Engine.forget`), so nothing may
make it again before the page is next opened, and the next visit is a whole
one. Each page is loaded from its blob, as a board loads it.
"""

import sys
import traceback
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_game_pages as G  # noqa: E402
import ui_draw  # noqa: E402
import uitree_aot  # noqa: E402
import uitree_c  # noqa: E402
from test_uitree_aot import compiled  # noqa: E402,F401
from ws_helpers import boot_on_fixture, build_desktop_ws, build_ws, make_drv  # noqa: E402

LONG = 60           # frames after a page is left: more than any of its work takes


@pytest.fixture
def touched(monkeypatch, compiled):  # noqa: F811
    """Each store made again for a page that was let go and not opened since."""
    monkeypatch.setattr(uitree_aot, "BLOBS", compiled.pages)
    C, out = uitree_c.CEngine, []
    forget, made, opened = C.forget, C._made, C.open

    def let_go(self):
        forget(self)
        self._gone = True

    def store(self):
        if self._x is None and getattr(self, "_gone", False):
            out.append((self.pages[0].__name__, traceback.format_stack(limit=8)))
        return made(self)

    def visit(self, *a, **k):
        self._gone = False
        return opened(self, *a, **k)
    monkeypatch.setattr(C, "forget", let_go)
    monkeypatch.setattr(C, "_made", store)
    monkeypatch.setattr(C, "open", visit)
    return out


@pytest.fixture(autouse=True)
def _input_kind():
    was = ui_draw.input_kind()
    yield
    ui_draw.input_kind(was)


class Rig:
    def __init__(self, tmp_path, monkeypatch, desk):
        boot_on_fixture(monkeypatch)
        self.ws = (build_desktop_ws if desk else build_ws)(tmp_path)
        self.drv = make_drv(self.ws)
        self.sl = self.ws.settings_layer
        self.ws.home.go_home()
        self.frames(3)

    def frames(self, n):
        for _ in range(n):
            self.drv.frame(1 / 30)

    def page(self, name, n=2):
        self.ws.open_settings()
        self.frames(1)
        self.sl.open_page(name)
        self.frames(n)

    def engine(self, name):
        if name in self.sl.pages.PAGES:
            return self.sl.pages._page(name)
        held = self.sl._page(name)
        return getattr(held, "engine", None) or held.page

    def left(self, name, touched):
        """Left by going home, then long enough for whatever it had begun."""
        e = self.engine(name)
        assert e._x is not None, "the page was not up"
        self.ws.home.go_home()
        assert e._x is None, "a page left keeps its store"
        self.frames(LONG)
        assert e._x is None and not touched, touched
        self.page(name, 4)              # and the next visit is a whole one
        assert self.engine(name)._x is not None and self.sl.page == name
        assert not touched, touched


def _asked(r, monkeypatch):
    """Back up now, up to its question."""
    import backups_ui
    monkeypatch.setattr(backups_ui, "SLICE_MS", 0)
    docs = Path(r.ws.carts_root).parent / "files" / "Documents"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "a.txt").write_text("note" * 4000)
    r.page("backups")
    held = r.sl._page("backups")
    held._say(backups_ui.now)
    for _ in range(3000):
        r.ws.mark_dirty()
        r.frames(1)
        if held.page.s._v["view"] == "ask":
            return held
    raise AssertionError("still at %r" % held.page.s._v["view"])


def _question(r, monkeypatch):
    _asked(r, monkeypatch)
    return "backups"


def _copying(r, monkeypatch):
    import backups_ui
    held = _asked(r, monkeypatch)
    held._say(backups_ui.everything)
    r.ws.mark_dirty()
    r.frames(1)
    assert held.busy()
    return "backups"


def _scan(r, monkeypatch):
    asked = []

    def poll():
        asked.append(1)
        return None if len(asked) < 30 else [("Late", -40, True)]
    monkeypatch.setattr(r.ws.wifi, "scan_poll", poll, raising=False)
    r.page("wifi")
    assert r.sl.wifi_scanning
    return "wifi"


def _pictures(r, monkeypatch):
    r.page("appearance", 1)             # its tiles are drawn one a frame
    return "appearance"


def _typed(r, monkeypatch):
    r.page("wifi")
    r.sl.wifi_pick = [n for n in r.sl.wifi_nets if n[2]][0][0]
    r.frames(2)
    for c in "ab":
        r.drv.type_char(ord(c))
        r.frames(1)
    return "wifi"


def _keyboard(r, monkeypatch):
    """The on-screen keyboard up over the page's field."""
    r.ws.use_inputs([("touch", "touch"), ("local", "touch")])
    ui_draw.input_kind("touch")
    r.page("wifi")
    r.sl.wifi_pick = [n for n in r.sl.wifi_nets if n[2]][0][0]
    r.frames(4)
    assert r.ws.osk.shown
    return "wifi"


def _dragged(r, monkeypatch):
    r.page("licences")
    x, y, w, h = r.sl._content()
    r.drv.touch(x + w // 2, y + h // 2)
    r.frames(1)
    r.drv.touch_drag(x + w // 2, y + h // 2 - 40)
    r.frames(1)
    return "licences"


def _themed(r, monkeypatch):
    r.page("appearance", 8)
    r.sl._page("appearance").change("accent", (200, 40, 40))
    return "appearance"


def _resized(r, monkeypatch):
    r.page("tz")
    r.ws.look.set_font_scale(2 if r.ws.look.font_scale == 1 else 1)
    r.frames(2)
    if r.sl.page is None:               # the desk laid out as a handheld is back on the first page
        r.page("tz")
    return "tz"


MOMENTS = {"a scan": _scan, "a copying": _copying, "a question": _question, "pictures": _pictures,
           "a typed word": _typed, "a drag": _dragged, "a new theme": _themed, "the keyboard": _keyboard, "a new text size": _resized}


@pytest.mark.parametrize("desk", (True, False), ids=("desk", "handheld"))
@pytest.mark.parametrize("moment", sorted(MOMENTS))
def test_nothing_touches_a_page_left_during(tmp_path, monkeypatch, touched, moment, desk):
    r = Rig(tmp_path, monkeypatch, desk)
    r.left(MOMENTS[moment](r, monkeypatch), touched)


def test_a_window_closed_under_the_finger_that_drags_its_page(tmp_path, monkeypatch, touched):
    r = Rig(tmp_path, monkeypatch, True)
    e = r.engine(_dragged(r, monkeypatch))
    assert e._x is not None
    r.ws.wm.close_window_kind("settings")
    r.drv.touch_drag(300, 200)
    r.frames(2)
    r.drv.touch_up()
    r.frames(LONG)
    assert e._x is None and not touched, touched


def test_the_pause_card_over_a_games_own_page(tmp_path, monkeypatch, touched):
    """The game's page keeps its store while the game runs, under the card and
    after it; the card's goes each time, and the game's with the game."""
    ws, drv = G._open(tmp_path)
    eng = G._gt(ws).eng
    assert eng._x is not None and G._top(ws) is not None
    for _ in range(2):
        store = eng._x
        ws.pause.show()
        G._frames(drv, 4)
        card = ws.pause._page
        assert card._x is not None
        ws.pause.close()
        G._frames(drv, 4)
        assert card._x is None and eng._x is store and G._top(ws) is not None
    ws.pause.show()
    G._frames(drv, 4)
    ws.pause.chosen("Quit")
    G._frames(drv, LONG)
    assert eng._x is None and not touched, touched


def test_an_update_left_while_it_downloads(tmp_path, monkeypatch, touched):
    import test_web_update as W
    r = Rig(tmp_path, monkeypatch, False)
    steps = []

    class Ota(W._FakeOta):
        error = None

        def cancel(self):
            pass

        def download_cancel(self):
            steps.append("cancelled")

        def download_step(self):
            steps.append(1)
            return True
    r.ws.updater = Ota()
    uu = r.ws.update_ui
    uu.open_update_online()
    uu._upd_phase = "downloading"
    r.ws.mark_dirty()
    r.frames(3)
    e = uu._page()
    assert e._x is not None and 1 in steps
    r.ws.home.go_home()
    r.frames(LONG)
    assert steps[-1] == "cancelled" and e._x is None and not touched, (steps[-3:], touched)
