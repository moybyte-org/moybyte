"""The Zero's serve loop (`zero_host.pump`): a turn that raises is said and
the loop goes on, Ctrl-C still drops it to the REPL, and every turn feeds the
kernel's task watchdog, which the loop's end stops feeding; a join's wait
inside a turn feeds it too, while it is armed."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "device"))

import zero_host  # noqa: E402


class _Clock:
    """MicroPython's `time` as the loop uses it, its clock stepped by hand."""

    def __init__(self):
        self.ms = 0

    def sleep_ms(self, ms):
        self.ms += ms

    def ticks_ms(self):
        return self.ms

    def ticks_diff(self, a, b):
        return a - b


class _Kernel:
    """moy_kernel's watchdog half: what was fed, and whether it rests."""

    def __init__(self):
        self.log = []
        self.armed = False

    def watchdog(self):
        return (self.armed, 15000, 0, 0)

    def feed(self):
        self.log.append("feed")

    def rest(self):
        self.log.append("rest")


@pytest.fixture
def loop(monkeypatch):
    monkeypatch.setattr(zero_host, "time", _Clock())
    monkeypatch.setattr(zero_host, "_TURN", [None])
    monkeypatch.setattr(zero_host, "moy_kernel", _Kernel())
    return zero_host


def test_a_turn_that_raises_is_said_and_the_loop_goes_on(loop, capsys):
    calls = []

    def turn():
        calls.append(1)
        if len(calls) <= 3:
            raise MemoryError("memory allocation failed, allocating 4096 bytes")
        if len(calls) == 4:
            raise OSError(113)
        raise KeyboardInterrupt

    loop._TURN[0] = turn
    with pytest.raises(KeyboardInterrupt):
        loop.pump()
    assert len(calls) == 5
    said = [ln for ln in capsys.readouterr().out.splitlines() if "ZERO turn ERR" in ln]
    # The same MemoryError three turns running is said once; another error at once.
    assert said == ["ZERO turn ERR MemoryError: memory allocation failed, allocating 4096 bytes",
                    "ZERO turn ERR OSError: 113"]


def test_the_same_error_is_said_again_after_a_second(loop, capsys):
    n = [0]

    def turn():
        n[0] += 1
        if n[0] > 150:
            raise KeyboardInterrupt
        raise ValueError("bad")

    loop._TURN[0] = turn
    with pytest.raises(KeyboardInterrupt):
        loop.pump()
    said = [ln for ln in capsys.readouterr().out.splitlines() if "ZERO turn ERR" in ln]
    assert said == ["ZERO turn ERR ValueError: bad"] * 2


def test_every_turn_is_fed_and_ctrl_c_stops_the_feed(loop):
    seen = []

    def turn():
        seen.append(list(loop.moy_kernel.log))
        if len(seen) == 3:
            raise KeyboardInterrupt
        if len(seen) == 2:
            raise OSError(113)      # a failed turn is still a turn the loop came round to

    loop._TURN[0] = turn
    with pytest.raises(KeyboardInterrupt):
        loop.pump()
    # each turn runs after its feed, and the REPL the interrupt drops to is not watched
    assert seen == [["feed"], ["feed"] * 2, ["feed"] * 3]
    assert loop.moy_kernel.log == ["feed"] * 3 + ["rest"]


def test_no_turn_neither_feeds_nor_arms(loop):
    loop.pump()
    assert loop.moy_kernel.log == ["rest"]


class _Radio:
    """moy_net's station half, joined to nothing: every network is silent."""

    def __init__(self):
        self.joins = []

    def wifi_on(self):
        pass

    def wifi_connect(self, ssid, password):
        self.joins.append(ssid)

    def wifi_status(self):
        return (True, False, False, 0, None, 201)

    def wifi_disconnect(self):
        pass


@pytest.mark.parametrize("armed", [True, False])
def test_an_improv_join_that_never_answers_feeds_the_watchdog_while_armed(
        loop, monkeypatch, armed):
    """Improv's join to a network that is not there waits its 15 s and then
    walks back onto the saved networks (connect), all inside one turn: longer
    than the watchdog's timeout, so the wait feeds it every poll while the
    loop has it armed, and not at all before the loop (setup's join)."""
    radio = _Radio()
    monkeypatch.setattr(zero_host, "moy_net", radio)
    monkeypatch.setattr(zero_host, "_networks", lambda: [{"ssid": "bench", "password": "x"}])
    loop.moy_kernel.armed = armed
    assert loop.ImprovBoard().join("nowhere", "pw") is None
    assert radio.joins == ["nowhere", "bench", "bench"]
    assert loop.moy_kernel.log == ["feed"] * (3 * 15000 // 250 if armed else 0)
