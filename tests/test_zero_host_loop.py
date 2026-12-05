"""The Zero's serve loop (`zero_host.pump`): a turn that raises is said and
the loop goes on, and Ctrl-C still drops it to the REPL."""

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


@pytest.fixture
def loop(monkeypatch):
    monkeypatch.setattr(zero_host, "time", _Clock())
    monkeypatch.setattr(zero_host, "_TURN", [None])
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
