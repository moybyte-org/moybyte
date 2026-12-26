"""A check that needs a device a service holds (tests/on_glass.py,
`services_aside`): the service stopped, and running again after."""

import types

import pytest

import on_glass


class Board:
    """The console's end: two services, `mesh` with the LoRa radio, `clock`
    with nothing; the statements run here as the board runs them."""

    def __init__(self, monkeypatch, stops=True, starts=True):
        self.live = {"mesh": 7, "clock": 9}
        find = lambda n: types.SimpleNamespace(pid=self.live[n]) if n in self.live else None  # noqa: E731

        def stop(pid):
            if stops:
                self.live = {n: p for n, p in self.live.items() if p != pid}

        def start(ws, cart):
            if starts:
                self.live[cart["id"]] = 12
        for name, mod in (
                ("scheduler", dict(SCHED=types.SimpleNamespace(find=find), start_cart=start)),
                ("console_services", dict(_app_carts=lambda ws: [(n, {"id": n}) for n in ("clock", "mesh")])),
                ("moy_lora", dict(owner=lambda: self.live.get("mesh", 0))),
                ("moy_mic", dict(owner=lambda: 0))):
            monkeypatch.setitem(__import__("sys").modules, name, types.SimpleNamespace(**mod))
        self.g = {"ws": types.SimpleNamespace(procs=types.SimpleNamespace(stop_service=stop))}

    def pyexec(self, code, strict=False):
        exec(code, self.g)  # noqa: S102

    def pyval(self, expr, strict=False):
        return eval(expr, self.g)  # noqa: S307

    def drain(self, secs):
        pass


def test_the_holder_alone_is_stopped_and_runs_again_after(monkeypatch):
    b = Board(monkeypatch)
    back = on_glass.services_aside(b, "moy_lora", "moy_mic")
    assert b.live == {"clock": 9}
    back()
    assert b.live == {"clock": 9, "mesh": 12}
    assert not hasattr(b.g["ws"], "_aside")


def test_a_free_device_stops_nothing(monkeypatch):
    b = Board(monkeypatch)
    assert on_glass.services_aside(b, "moy_mic") is None
    assert b.live == {"mesh": 7, "clock": 9}


def test_a_service_that_does_not_come_back_fails_the_check(monkeypatch):
    b = Board(monkeypatch, starts=False)
    back = on_glass.services_aside(b, "moy_lora")
    with pytest.raises(AssertionError, match="not running again.*mesh"):
        back()


def test_a_device_still_held_fails_by_name(monkeypatch):
    b = Board(monkeypatch, stops=False)
    clock = iter(range(0, 100, 3))
    monkeypatch.setattr(on_glass.time, "monotonic", lambda: next(clock))
    with pytest.raises(AssertionError, match="still held with mesh stopped: moy_lora"):
        on_glass.services_aside(b, "moy_lora")
