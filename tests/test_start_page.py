"""The app a console starts in is the shell's business (runtime/shell/front_page.py): it counts the
time nobody was there, brings the page back over what is in front and leads HOME to it. Proved with
Wall Clock (tests/fixtures/apps/wallclock.moy), which has not one line for any of it."""

import json
import pathlib
import shutil

import pytest

from runtime import front_page, scheduler as S, settings_rows

DT = 1 / 60
CLOCK = "local.wallclock"
GAME = "function _update() end\nfunction _draw() cls(3) end\n"
SRC = pathlib.Path(__file__).parent / "fixtures" / "apps" / "wallclock.moy"


def _fresh():
    S.SCHED.reset()
    for wid in list(S.SCHED._plain):        # the last console's wakes hold that console
        S.SCHED.plain_cancel(wid)


@pytest.fixture(params=["handheld", "desk"])
def con(request, tmp_path, monkeypatch):
    """The console at its clock, `idle[0]` the seconds nobody touched it."""
    from runtime.host_app import ConsoleDriver, build_workstation
    root = tmp_path / "carts"
    root.mkdir()
    shutil.copytree(SRC, root / "local.wallclock.moy")
    main = root / "local.wallclock.moy" / "main.lua"
    main.write_text(getattr(request.function, "edit", str)(main.read_text()))
    for cid, kind in (("local.other", {"type": "app"}), ("local.game", {})):
        d = root / (cid + ".moy")
        d.mkdir()
        (d / "manifest.json").write_text(json.dumps({
            "format": "moy-1", "title": cid.split(".")[1].title(), "id": cid, "runtime": "lua",
            "main": "main.lua", "moybyte": kind}))
        (d / "main.lua").write_text(GAME)
    idle = [0]
    monkeypatch.setattr(front_page, "_idle_secs", lambda: idle[0])
    _fresh()
    desk = request.param == "desk"
    ws = build_workstation(str(root), **({"sys_size": (1024, 600), "windowed": True} if desk
                                         else {"sys_size": (480, 320)}))
    ws.drv, ws.idle, ws.desk = ConsoleDriver(ws), idle, desk
    ws.front_page.pick(CLOCK)
    frames(ws, 30)
    assert ws.front_page.shows()
    yield ws
    _fresh()


def frames(ws, n=6):
    for _ in range(n):
        ws.drv.frame(DT)


def app(ws, cid):
    return next(c for c in ws.carts.all if c.get("id") == cid)


def nobody(ws, secs):
    """Nobody touched the console for `secs`, and the page's wake looks."""
    ws.idle[0] = secs
    S.SCHED.plain_cancel(ws.front_page._wake)
    ws.front_page._look()
    ws.front_page._count(1000)          # (its own next look finds somebody)
    frames(ws, 20)
    ws.idle[0] = 0
    return ws.front_page.shows()


def test_it_comes_back_over_the_home_after_as_long_as_settings_says(con):
    ws = con
    ws.home.home_key()
    frames(ws)
    assert ws.front_page._over_home()
    assert not nobody(ws, 179) and nobody(ws, 180)
    ws.front_page.set_back(60)
    ws.home.home_key()
    frames(ws)
    assert not nobody(ws, 59) and nobody(ws, 60)


@pytest.mark.parametrize("what", ["local.other", "local.game", "settings"])
def test_it_comes_over_another_app_after_ten_minutes_and_that_is_put_aside(con, what):
    ws = con
    if what == "settings":
        ws.open_settings()
    else:
        ws.open(app(ws, what))
    frames(ws)
    assert not ws.front_page.shows()
    assert not nobody(ws, 599) and nobody(ws, 600)
    if what != "settings":
        assert [p.run.project.cart["id"] for p in ws.procs.list] == [what], "waits, not ended"


def title(ws):
    return ws.bar_layer.page_named("tool")


@pytest.mark.parametrize("over", [None, "local.other"])
def test_it_is_back_on_its_first_page(con, over):
    ws = con
    ws.drv.press("a")
    frames(ws, 20)
    assert title(ws) == "Kitchen timer"
    if over:
        ws.open(app(ws, over))
        frames(ws)
    assert nobody(ws, 600 if over else 180)
    assert title(ws) == "Wall Clock"
    assert not ws.front_page._deep_in and ws.front_page.state == front_page._WATCHED or ws.front_page.state == 0


def test_somebody_who_comes_as_it_goes_back_stays_where_they_are(con):
    ws = con
    ws.drv.press("a")
    frames(ws, 20)
    ws.front_page._deep_in, ws.front_page.state, ws.idle[0] = True, front_page._WATCHED, 0
    frames(ws, 20)
    assert title(ws) == "Kitchen timer" and not ws.front_page._deep_in


@pytest.mark.parametrize("over", [None, "local.other"])
def test_a_page_that_says_stay_is_not_left(con, over):
    """`ui.page(..., stay=)`: a timer that runs keeps its page, and the app or the game over it."""
    ws = con
    ws.drv.press("a")
    frames(ws, 20)
    assert title(ws) == "Kitchen timer"
    ws.drv.press("a")                   # a minute on it
    frames(ws, 20)
    if over:
        ws.open(app(ws, over))
        frames(ws)
    ends = over and not ws.desk         # (a handheld ends the app another is opened over)
    assert nobody(ws, 5000) == (not over or ends)
    if not over:
        assert title(ws) == "Kitchen timer"
        assert ws.front_page._wake is not None, "it looks again"


test_a_page_that_says_stay_is_not_left.edit = lambda main: main.replace(
    '{ title = "Kitchen timer" }', '{ title = "Kitchen timer", stay = "secs" }')


def test_never_is_never_and_leaves_no_wake(con):
    ws = con
    ws.front_page.set_back(0)
    assert ws.front_page._wake is None
    ws.home.home_key()
    ws.front_page.set_back(60)
    assert ws.front_page._wake is not None
    ws.front_page.pick(None)
    assert ws.front_page._wake is None


@pytest.mark.parametrize("why", ["question", "words", "match", "update"])
def test_it_never_comes_over_what_waits_for_somebody(con, monkeypatch, why):
    ws = con
    ws.open(app(ws, "local.other"))
    frames(ws)
    if why == "question":
        ws.confirm.ask(None, lambda: None)
    elif why == "words":
        monkeypatch.setattr(ws.input_policy, "typing", lambda: True)
    elif why == "match":
        ws.run.player.netplay = object()
    elif why == "update":
        monkeypatch.setattr(ws.wm, "top_is", lambda k, f=ws.wm.top_is: k == "update" or k != "desktop" and f(k))
    ws.idle[0] = 5000
    ws.front_page._look()
    assert not front_page._FRONT.due and ws.front_page._wake is not None, "it looks again"
    ws.run.player.netplay = None


def test_music_counts_as_somebody(monkeypatch):
    import devices
    monkeypatch.setattr(devices, "MEDIA", [7])
    assert front_page._idle_secs() == 0


def test_the_home_key_leads_to_it_and_there_to_the_home(con):
    ws = con
    for _ in range(2):
        ws.home.home_key()
        frames(ws)
        assert ws.front_page._over_home()
        ws.home.home_key()
        frames(ws)
        assert ws.front_page.shows()
    ws.open_settings()
    frames(ws)
    ws.home.home_key()
    frames(ws)
    assert ws.front_page.shows()


def test_the_home_key_is_the_home_s_where_the_page_is_gone(con):
    ws = con
    ws.carts.all.remove(app(ws, CLOCK))
    ws.open_settings()
    frames(ws)
    ws.home.home_key()
    frames(ws)
    assert not ws.front_page.shows() and ws.notice_up is None


def test_the_wake_itself_brings_it(con, monkeypatch):
    import time
    ws = con
    monkeypatch.setattr(front_page, "BACKS", (1,))
    monkeypatch.setattr(front_page, "BACK_DEFAULT", 1)
    ws.home.home_key()
    frames(ws)
    ws.idle[0] = 1
    ws.front_page._count()
    end = time.monotonic() + 5
    while not ws.front_page.shows() and time.monotonic() < end:
        time.sleep(.05)
        frames(ws, 1)
    assert ws.front_page.shows()


def test_settings_says_all_of_it_in_one_group(con):
    ws = con
    ws.open_settings()
    frames(ws, 2)
    s = settings_rows.s
    assert s.front == CLOCK and s.front_back == "180"
    ws.settings_layer._host.focus("front_back")
    frames(ws, 2)
    for down in (True, False):
        ws.drv.hold("right", down)
        ws.drv.frame(DT)
    assert ws.front_page.back_secs() == 600 and ws.system.get("front_back") == 600
    assert "10 minutes" in settings_rows.BACK_SAID
