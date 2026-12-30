"""Moy Home makes the console a device in the home: switched on behind the gear, added once on the
console's own page, and then held by the service (house.lua, moybyte.house)."""

import socket
import types

import pytest

import test_moy_house as H
from runtime import settings_model
from test_moyhome_pages import _title
from test_moyhome_service import BELL, Room, _iso
from test_moy_house import ports  # noqa: F401 -- a fixture

GEAR, ROW, SWITCH, ADD = (1232, 50), (500, 568), (1200, 130), (640, 473)


class Told(Room):
    def frame(self):
        H.run()
        super().frame()

    def tap(self, at):
        self.drv.touch(*at)
        self.rest(0.1)
        self.drv.touch_up()
        self.rest(0.6)

    def says(self):
        return self.lua("home_now().shown.house_is")

    def switch(self):
        self.tap(GEAR)
        self.tap(ROW)
        assert _title() == "In Home Assistant"
        self.tap(SWITCH)

    def pair(self, port):
        """The console added in the home: the client's end of the line."""
        self.switch()
        self.until(lambda: self.says() == "Not added yet.")
        self.rest(0.3)
        self.tap(ADD)
        page = self.ws.pair_home
        self.until(lambda: self.ws.screen == "pairhome" and page.step == "shown" and len(page.key) == 44)
        door = []

        def opens():                                    # (the page is there a moment before its door)
            try:
                door.append(socket.create_connection(("127.0.0.1", port)))
            except ConnectionRefusedError:
                return False
            return True
        self.until(opens)
        h = H.House(door[0], page.key)
        h.hello()
        h.arrive()
        self.until(lambda: page.step == "over" and page.good)
        page.leave()
        return page

    def met(self, ha, typed):
        """The home as it is called back."""
        ha.setblocking(False)
        got = []

        def came():
            try:
                got.append(ha.accept()[0])
            except BlockingIOError:
                return False
            return True
        self.until(came)
        h = H.House(got[0], typed)
        h.hello()
        h.arrive()
        return h


@pytest.fixture
def room(tmp_path, ports):  # noqa: F811
    a = Told(tmp_path)
    yield a
    a.close()


def test_it_is_off_until_a_person_switches_it_on(room):
    from runtime.scheduler import SCHED
    room.rest(1.5)
    assert room.lua("prefs.get('housed')") == "nil"
    assert H.N.house_state(room.svc().pid) <= H.OFF
    room.switch()
    room.until(lambda: H.N.house_state(room.svc().pid) == H.UNPAIRED)
    room.tap(SWITCH)
    room.until(lambda: H.N.house_state(room.svc().pid) <= H.OFF)
    assert room.says() == "" and SCHED.find("moyhome") is not None


def test_added_once_the_service_holds_it_and_does_what_the_home_wants(room, ports):  # noqa: F811
    port, ha = ports
    keys = []
    start = room.ws.pair_home.start

    def kept():
        start()
        keys.append(room.ws.pair_home.key)
    room.ws.pair_home.start = kept
    dark = []                               # the simulator has no idle ladder
    room.ws.idle_ladder = types.SimpleNamespace(out=lambda: bool(dark), wake=dark.clear, sleep=lambda: dark.append(1),
                                                stay=lambda *a: None)
    room.pair(port)
    h = room.met(ha, keys[0])
    room.until(lambda: H.N.house_state(room.svc().pid) == H.HERE)
    room.until(lambda: room.says() == "Connected.")
    h.send(42, H.key(3) + H.field(2, H.field(4, "Door")) + H.field(2, H.field(4, "Somebody is there")))
    room.until(lambda: "Door: Somebody is there" in room.told())          # all of it in a popup
    h.send(32, H.key(2) + H.field(2, 1) + H.field(3, 1) + H.field(4, 1) + H.field(5, 0.5))
    room.until(lambda: settings_model.level(room.ws, "brightness")[0] == 3)
    h.send(32, H.key(2) + H.field(2, 1) + H.field(3, 0))
    room.until(lambda: dark)
    room.aside()
    h.send(42, H.key(3) + H.field(2, H.field(4, "Post")) + H.field(2, H.field(4, "A parcel")))
    room.until(lambda: "Post: A parcel" in room.told())
    assert room.svc().strikes == 0


def _paired():
    """Whether the console keeps Moy Home's pairing."""
    import ctypes
    lib, key, at = H.moy_http_face._lib(), ctypes.create_string_buffer(64), ctypes.create_string_buffer(256)
    return lib.moy_vault_house(b"moyhome", key, ctypes.c_size_t(64), at, ctypes.c_size_t(256)) == 1 and key.value != b""


def _kept(room):
    """The keys the console's page shows from here on."""
    keys, start = [], room.ws.pair_home.start

    def kept():
        start()
        keys.append(room.ws.pair_home.key)
    room.ws.pair_home.start = kept
    return keys


def test_a_window_that_comes_later_hears_how_it_stands(room):
    """The service has the device since the console started, and its word changed long ago."""
    room.switch()
    room.until(lambda: room.says() == "Not added yet.")
    room.crash()
    room.rest(1)
    room.ws.home.launch_named("Moy Home")
    room.until(lambda: room.ws.run.player.cart_error is None)
    room.window = room.ws.run.player
    room.until(lambda: room.link() == "ok")
    room.rest(0.5)
    room.tap(GEAR)
    room.tap(ROW)
    assert _title() == "In Home Assistant"
    room.until(lambda: room.says() == "Not added yet.", 4)


def test_the_house_s_service_listens_again_once_something_calls(room):
    """It was there for the switch alone, and the window that took the line answers no more."""
    room.switch()
    room.until(lambda: room.says() == "Not added yet.")
    rows = room.ws.app_prefs.rows("moyhome")
    was = rows.get("calls")
    rows.set("calls", [])
    room.ws.notices.open_beside(next(c for c in room.ws.carts.all if c["title"] == "Star Catcher"))
    room.until(lambda: room.lua("home_now().src") == "nil")
    room.rest(3)
    assert room.svc() is not None and room.lines() == 0
    room.back()                                         # (the window keeps what calls again)
    room.rest(2)
    assert rows.get("calls") == was
    room.lua("(function() moybyte.send = function() return 0 end return 1 end)()")
    room.until(lambda: room.lines() == 2)


def test_messages_without_end_do_not_push_a_ring_off_the_list(running_clock, room, ports):  # noqa: F811
    keys = _kept(room)
    room.pair(ports[0])
    h = room.met(ports[1], keys[0])
    room.until(lambda: H.N.house_state(room.svc().pid) == H.HERE)
    room.aside()
    for i in range(400):
        h.send(42, H.key(3) + H.field(2, H.field(4, "Wash %d" % i)) + H.field(2, H.field(4, "x" * 200)))
        if i == 200:
            room.is_(BELL, _iso())
        if i % 8 == 7:
            room.frame()
    room.until(lambda: "Someone is at the door" in room.told(), 5)
    room.until(lambda: room.told()[-1].startswith("Wash 399: x"))   # the last is not lost
    assert len(room.told()) <= 5 and "Someone is at the door" in room.told()


def test_the_key_goes_with_its_app(room, ports):  # noqa: F811
    from runtime import cart_manager
    pkg, install = cart_manager._removal()
    room.pair(ports[0])
    room.until(lambda: H.N.house_state(room.svc().pid) not in (H.UNPAIRED, H.OFF))
    met = _paired()
    folder = next(c for c in room.ws.carts.all if c["title"] == "Moy Home")["path"].rsplit("/", 1)[-1]
    for _ in pkg.removed(install(room.ws), folder):
        room.drv.frame(1 / 30)
    assert met and not _paired()


@pytest.mark.parametrize("again", [False, True])
def test_a_page_s_delete_takes_the_key_too_and_a_rewrite_keeps_it(room, ports, again):  # noqa: F811
    import json
    import os
    from test_moy_webhost import wh
    ws = room.ws
    room.pair(ports[0])
    met = _paired()
    path = next(c for c in ws.carts.all if c["title"] == "Moy Home")["path"]
    folder = path.rsplit("/", 1)[-1]
    ops = [{"p": folder, "dc": 1}]
    if again:
        with open(os.path.join(path, "manifest.json"), encoding="utf-8") as f:
            ops.append({"p": folder + "/manifest.json", "t": f.read()})
        ops.append({"p": folder + "/main.lua", "t": "function _draw() end\n"})
    h = wh.WebHost(str(ws.carts_root), port=0, on_sync=ws.carts.synced, on_died=ws.carts.died)
    h.handle_http("GET", "/carts.json", b"")
    r = h.handle_http("POST", "/sync", json.dumps({"v": 1, "ops": ops}).encode())
    assert json.loads(r.partition(b"\r\n\r\n")[2])["ok"] == len(ops), r
    h.poll()
    assert met and _paired() == again
