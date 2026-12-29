"""The page a person pairs the console with their Home Assistant on
(runtime/system/pair_home.py), over the kernel's own pairing and a client of
ours that types the key."""

import socket

import pytest

import test_moy_house as H
from runtime import devices, pair_home
from runtime.scheduler import SCHED
from test_app_secrets import ws  # noqa: F401 -- a fixture
from test_moy_house import ports  # noqa: F401 -- a fixture

N = H.N


@pytest.fixture
def page(ws, ports, monkeypatch):  # noqa: F811
    ws.cart = None
    monkeypatch.setattr(devices, "console", ws)
    assert N.house_open(H.APP, H.SPEAKER) == 0
    p = ws.pair_home
    p.open(H.APP)
    yield p
    p.leave()


def beat(p):
    p._on_beat()
    p.ws.frame(1 / 30)


def test_the_key_on_the_glass_pairs_the_console(ws, page, ports):  # noqa: F811
    p = page
    beat(p)
    assert ws.screen == pair_home.KIND and p.step == "shown" and len(p.key) == 44
    H.run()
    h = H.House(socket.create_connection(("127.0.0.1", ports[0])), p.key)
    assert h.hello()[0] == N_NAME(ws)
    h.arrive()
    h.next()
    beat(p)
    assert (p.step, p.good, p.key, p.why[0]) == ("over", True, "", "Connected") and not p.note
    p.leave()
    assert ws.screen != pair_home.KIND
    # Asked for again it says so, and can end it.
    p.open(H.APP)
    beat(p)
    assert p.step == "is" and "Home Assistant 2026.12.4" in p.why[1]
    p.ui.page().run(p.disconnect, action="disconnect")
    beat(p)
    assert N.house_state(H.APP) in (H.HERE, H.UNPAIRED) and p.why[0] == "Disconnected"


def N_NAME(ws):  # noqa: F811
    from runtime import ssh_service
    return ssh_service.hostname(ws).encode()


def test_a_page_left_listens_no_more(ws, page, ports):  # noqa: F811
    H.run()
    page.leave()
    assert page.key == "" and N.house_pairing() == 0
    H.run()
    with pytest.raises(ConnectionRefusedError):
        socket.create_connection(("127.0.0.1", ports[0]))


def test_what_an_older_home_assistant_is_told():
    assert pair_home.late("Home Assistant 2026.9.4") and pair_home.late("Home Assistant 2025.12.0")
    assert not pair_home.late("Home Assistant 2026.10.0") and not pair_home.late("Home Assistant 2027.1.0.dev0")
    assert not pair_home.late("") and not pair_home.late("aioesphomeapi")


def test_only_a_program_in_front_that_offers_something_asks(ws, ports, monkeypatch):  # noqa: F811
    from runtime import front
    monkeypatch.setattr(devices, "console", ws)
    assert pair_home.ask(H.APP) == 0                # it offers nothing
    assert N.house_open(H.APP, H.SPEAKER) == 0
    monkeypatch.setattr(front.FRONT, "on_screen", lambda: H.APP + 1)
    assert pair_home.ask(H.APP) == 0                # and is not in front
    took = []
    monkeypatch.setattr(front.FRONT, "on_screen", lambda: H.APP)
    monkeypatch.setattr(front.FRONT, "take", lambda pid, why, go: took.append(pid) or go())
    assert pair_home.ask(H.APP) == 1 and took == [H.APP] and ws.screen == pair_home.KIND
    ws.pair_home.leave()
    assert SCHED is not None
