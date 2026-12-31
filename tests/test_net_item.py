"""SSH's and the browser console's status item (runtime/system/net_item.py):
in the bar only while one serves, lit while someone is with the console,
its rows each serving service's address and state with a Turn off, and a
row to Settings, Running in the background."""

import pytest

from runtime import host_app
from runtime import net_item as N
from runtime import ssh_service
from runtime import scheduler as S
from runtime import status_items as SI
from runtime.status_items import ITEMS

DT = 1 / 30


class _Host:
    """The webhost's face the item and the switch read."""

    port = 80
    error = None

    def __init__(self):
        self.serving = False
        self.browsing = False

    def start(self):
        self.serving = True

    def stop(self, why=None):
        self.serving = False

    def url(self):
        return "http://192.168.1.151/"


class _Ssh:
    """moy_ssh as ssh_service reads it."""

    def __init__(self):
        self.session = False
        self.on = False

    def start(self, path):
        self.on = True

    def stop(self):
        self.on = False

    def parked(self):
        return True

    def in_session(self):
        return self.session

    signed_in = in_session

    def who(self):
        return ""


@pytest.fixture
def ws(tmp_path, monkeypatch):
    w = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(320, 240))
    w.webhost = _Host()
    srv = _Ssh()
    monkeypatch.setattr(ssh_service, "_N", srv)
    monkeypatch.setitem(ssh_service._state, "serving", False)
    monkeypatch.setitem(ssh_service._state, "name", None)
    frames(w)                       # the first frames boot the services: the item attached
    w.ssh = srv
    yield w
    S.SCHED.reset()


def frames(ws, n=3):
    for _ in range(n):
        ws.frame(DT)


def item():
    return N.NET.item if N.NET.item is not None and N.NET.item.pid else None


def rows():
    it = item()
    p = ITEMS.panels[it.k]
    return [(SI._KINDS[p.kind[r]], p.rid[r], p.label[r], p.value[r]) for r in range(p.n)]


def ssh_on(ws, session=False):
    ssh_service._state["serving"] = True
    ssh_service._state["name"] = "moybyte-beef"
    ws.ssh.session = session


def test_the_item_is_absent_while_nothing_serves(ws):
    assert N.NET.ws is ws
    assert item() is None and ITEMS.count() == 0


def test_the_browser_console_shows_it_dim_and_a_page_lights_it(ws):
    ws.web.turn(True, show=False)
    frames(ws)
    it = item()
    assert it is not None and it.visible and it.icon == N.ICON and it.app == N.TITLE
    assert it.state == SI.PAUSED
    assert ("text", "", "Browser console", "Waiting") in rows()
    ws.webhost.browsing = True
    frames(ws)
    assert item().state == SI.ON
    assert ("text", "", "Browser console", "Connected") in rows()
    ws.webhost.browsing = False
    frames(ws)
    assert item().state == SI.PAUSED


def test_ssh_shows_it_and_a_session_lights_it(ws):
    ssh_on(ws)
    frames(ws)
    assert item().state == SI.PAUSED
    assert rows() == [("text", "", "SSH", "Waiting"),
                      ("text", "", "moybyte-beef.local:22", ""),
                      ("button", "ssh", "Turn off", ""),
                      ("button", "services", "Running in the background", "")]
    ws.ssh.session = True
    frames(ws)
    assert item().state == SI.ON and rows()[0] == ("text", "", "SSH", "Connected")


def test_the_rows_list_each_service_that_serves(ws):
    ws.web.turn(True, show=False)
    ssh_on(ws, session=True)
    frames(ws)
    assert rows() == [("text", "", "Browser console", "Waiting"),
                      ("text", "", "192.168.1.151:80", ""),
                      ("button", "web", "Turn off", ""),
                      ("text", "", "SSH", "Connected"),
                      ("text", "", "moybyte-beef.local:22", ""),
                      ("button", "ssh", "Turn off", ""),
                      ("button", "services", "Running in the background", "")]
    assert item().state == SI.ON


def _press(rid):
    it = item()
    p = ITEMS.panels[it.k]
    r = [j for j in range(p.n) if p.rid[j] == rid][0]
    p._press(r, 1)


def test_turn_off_stops_its_service_and_the_last_takes_the_item(ws):
    ws.web.turn(True, show=False)
    ssh_on(ws)
    ws.system.set(ssh_service.SWITCH, True)
    frames(ws)
    _press("web")
    frames(ws)
    assert not ws.webhost.serving and ws.web.switched_on() is False
    assert [r[2] for r in rows()][0] == "SSH"
    _press("ssh")
    frames(ws)
    assert not ssh_service.serving() and ssh_service.switched_on(ws) is False
    assert item() is None and ITEMS.count() == 0


def test_the_last_row_opens_settings_on_running_in_the_background(ws):
    ws.web.turn(True, show=False)
    frames(ws)
    ws.widget_tap("control")
    assert ws.sysmenu.open
    _press("services")
    frames(ws)
    assert not ws.sysmenu.open
    assert ws.settings_layer.showing("services")


def test_a_quiet_frame_describes_nothing(ws, monkeypatch):
    ws.web.turn(True, show=False)
    frames(ws)
    g = ITEMS.gen
    monkeypatch.setattr(N.NET, "panel", lambda: pytest.fail("described again"))
    frames(ws, 5)
    assert ITEMS.gen == g


def test_a_test_that_leaves_ssh_serving_fails_by_name_and_the_next_begins_without_it(ws):
    """The suite's own guard (conftest's `_ssh_left_off`): SSH is one a
    process, so a stand-in left serving is every later test's."""
    import conftest
    ssh_on(ws)
    with pytest.raises(AssertionError, match="a_test left SSH's stand-in server"):
        conftest._ssh_left_off("a_test")
    assert not ssh_service.serving() and ssh_service._N is None
    conftest._ssh_left_off("the_next")


def test_the_last_turn_off_closes_the_menu_in_a_whole_frame(ws):
    """The row is pressed as the menu draws it, and with the item gone the menu closes under that
    draw: the frame ends without an error (the driver raises one)."""
    ws.web.turn(True, show=False)
    frames(ws)
    ws.widget_tap("control")
    drv = host_app.ConsoleDriver(ws)
    drv.frame(DT)
    comp = ws.sysmenu.comp
    x, y, w, h = comp.host.box("0.2/press")
    drv.click(x + w // 2, y + h // 2)
    for _ in range(4):
        drv.frame(DT)
    assert not ws.webhost.serving and not ws.sysmenu.open
