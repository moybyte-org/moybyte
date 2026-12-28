"""What an app that opens others shows in full screen opens full screen too
(`WindowedWM._lends`): Moy Home on a console on the wall, whose apps, games and
the console's own pages take its place and give it back."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from ws_helpers import no_unlock_banner, open_cart, quiesce  # noqa: E402

DT = 1 / 30
SIZES = ((800, 1280, 10.1), (1024, 600, 7.0))
APP = '''ui.app("%s", { icon = "calc" })
ui.page("p", function() ui.label("Hello") end)
ui.hook("look", function() set_theme("looks/a.json", "dark") end)
'''
LOOK = {"format": 2, "name": "figlook", "colors": {"dark": {"surface": "#203040"}, "light": {"surface": "#f0e0d0"}},
        "look": {"fam": "inter"}}


def _app(root, title, *permissions):
    d = root / (title.lower() + ".moy")
    os.makedirs(d / "looks")
    (d / "looks" / "a.json").write_text(json.dumps(LOOK))
    (d / "main.lua").write_text(APP % title)
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": title, "runtime": "lua", "main": "main.lua", "sources": ["main.lua"],
        "extensions": ["moybyte.uitree"], "moybyte": {"type": "app", "permissions": list(permissions)}}))


class Desk:
    """A P4's desk with app Front on it, which may open others, and Plain, which may not."""

    def __init__(self, tmp_path, size, front="Front", windowed=True):
        from runtime import app_perms, host_app
        root = tmp_path / "carts"
        host_app.moy_carts.ensure_dirs(str(root))
        _app(root, "Front", "launch", "installed", "appearance")
        _app(root, "Plain", "installed")
        self.ws = ws = no_unlock_banner(host_app.build_workstation(
            str(root), sys_size=size[:2], font_scale=1, windowed=windowed, panel_diagonal_in=size[2]))
        self.drv = host_app.ConsoleDriver(ws)
        for c in ws.carts.all:
            if c["title"] in ("Front", "Plain"):
                ws.consent.record(app_perms.app_id(c), ["launch", "installed", "appearance"])
        if windowed:
            ws.home.open_desk()
        quiesce(ws)
        open_cart(ws, front)
        self.frames(6)
        self.pid = ws.run.player.pid
        self.size = size[:2]

    def frames(self, n=4):
        for _ in range(n):
            self.ws.toast_until = 0
            self.drv.frame(DT)

    def full(self):
        self.ws.wm.toggle_max(self.ws.wm.windows["desktop"])
        self.frames()

    def lua(self, src):
        err = self.ws.run.player.lua.exec(src, "ask")
        assert err is None, err
        self.frames()

    def shows(self):
        """(key, size, whether full screen) of the window with the keys."""
        wm = self.ws.wm
        win = wm.windows[wm.focus_key]
        return wm.focus_key, (win.w, win.h), win.full()

    def close(self):
        self.ws.wm.close_window_kind(self.ws.wm.focus_key)
        self.frames()


@pytest.mark.parametrize("size", SIZES, ids=("upright", "wide"))
def test_every_app_and_a_game_take_the_whole_glass_and_give_it_back(tmp_path, size):
    d = Desk(tmp_path, size)
    d.full()
    ws, kinds = d.ws, {}
    for name, kind, cart in ws.home.installed():
        if cart["title"] not in ("Front", "Plain") and (kind == "app" or kind not in kinds.values()):
            kinds[name] = kind
    assert set(kinds.values()) == {"app", "game"} and {"artwork", "files", "storybook"} < set(kinds)
    for name in kinds:
        d.lua("open_app('%s')" % name)
        key, wh, full = d.shows()
        assert (wh, full) == (d.size, True), name
        assert key != "desktop" or ws.run.player.pid != d.pid, name + " did not open"
        d.close()
        assert ws.run.player.pid == d.pid and d.shows() == ("desktop", d.size, True), name
    assert not ws.system.get("win_full", {}).get("files")      # the desk's own is as it was


def test_console_is_settings_and_its_close_shows_the_app_again(tmp_path):
    d = Desk(tmp_path, SIZES[0])
    d.full()
    d.lua("assert(open_app('console'))")
    assert d.shows() == ("settings", d.size, True)
    d.close()
    assert d.ws.run.player.pid == d.pid and d.shows() == ("desktop", d.size, True)


def test_on_a_handheld_settings_goes_back_to_the_app(tmp_path):
    d = Desk(tmp_path, (320, 240, 2.8), windowed=False)
    d.lua("assert(open_app('console'))")
    assert d.ws.wm.top_is("settings")
    d.ws.exit_settings()
    d.frames()
    assert d.ws.wm.top_is_player() and d.ws.run.player.pid == d.pid and not d.ws.cart_error


def test_an_app_opened_from_there_knows_its_room_from_its_first_page(tmp_path):
    d = Desk(tmp_path, SIZES[0])
    d.full()
    d.lua("open_app('%s')" % next(n for n, _k, c in d.ws.home.installed() if c["title"] == "Plain"))

    assert d.ws.wm.app_window_content() == d.ws.wm.windows["desktop"].content_rect()[2:]


def test_what_it_opened_hands_the_glass_on(tmp_path):
    d = Desk(tmp_path, SIZES[1])
    d.full()
    d.lua("open_app('files')")
    d.ws.spine.open_app(d.ws.app("artwork"))
    d.frames()
    assert d.shows() == ("artwork", d.size, True)
    d.close()
    assert d.shows() == ("files", d.size, True)


def test_a_window_the_desk_already_has_comes_full_screen(tmp_path):
    d = Desk(tmp_path, SIZES[1])
    ws = d.ws
    ws.spine.open_app(ws.app("files"))
    d.frames()
    assert not d.shows()[2]
    ws.wm.bring_forward("desktop")
    d.full()
    d.lua("open_app('files')")
    assert d.shows() == ("files", d.size, True)


def test_the_desk_keeps_its_windows(tmp_path):
    """In a window it hands nothing on; nor does an app that may open no other, full screen or not."""
    d = Desk(tmp_path, SIZES[1])
    d.lua("open_app('files')")
    assert d.shows()[0] == "files" and not d.shows()[2]


def test_a_full_screen_app_that_opens_no_others_hands_nothing_on(tmp_path):
    d = Desk(tmp_path, SIZES[1], front="Plain")
    d.full()
    d.ws.spine.open_app(d.ws.app("files"))
    d.frames()
    assert d.shows()[0] == "files" and not d.shows()[2]
