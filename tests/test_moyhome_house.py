"""Moy Home makes the console a device in the home: switched on behind the gear, added once on the
console's own page, and then held by the service (house.lua, moybyte.house)."""

import socket
import types

import pytest

import test_moy_house as H
from runtime import settings_model
from test_moyhome_pages import _title
from test_moyhome_service import Room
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
        h = H.House(socket.create_connection(("127.0.0.1", port)), page.key)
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
    room.until(lambda: "Door" in room.told())
    h.send(32, H.key(2) + H.field(2, 1) + H.field(3, 1) + H.field(4, 1) + H.field(5, 0.5))
    room.until(lambda: settings_model.level(room.ws, "brightness")[0] == 3)
    h.send(32, H.key(2) + H.field(2, 1) + H.field(3, 0))
    room.until(lambda: dark)
    room.aside()
    h.send(42, H.key(3) + H.field(2, H.field(4, "Post")) + H.field(2, H.field(4, "A parcel")))
    room.until(lambda: "Post" in room.told())
    assert room.svc().strikes == 0
