"""A recipe's timer in Moy Home rings at its time, with its page open or not."""

import pytest

from moyhome_glass import Glass
from runtime import wallclock
from runtime.system import scheduler as S
from test_moyhome_pages import _title
from test_moyhome_service import _its_time_runs  # noqa: F401


@pytest.fixture
def glass(tmp_path, monkeypatch):
    a = Glass(tmp_path, monkeypatch)
    yield a
    a.close()


def _starts(a, secs):
    a.do("local s = home_now().shown s.step_secs, s.step_wait, s.dish, s.step, s.step_no = %d, '0:%02d', 'Eggs', 'Boil them', 1 "
         "ACTS.timer_key()" % (secs, secs))
    a.rest(0.3)


def _closed(a):
    a.ws.spine.exit_to_caller()
    a.rest(0.3)


def _opened(a):
    a.ws.home.launch_named("Moy Home")
    a.window = a.ws.run.player
    a.rest(1)


def test_closed_it_is_told_once_and_is_over(glass):
    _starts(glass, 3)
    _closed(glass)
    glass.until(lambda: glass.told() == ["Time's up"], 9)
    _opened(glass)
    glass.rest(2)
    assert _title() == "Home" and glass.s("timing") == "false" and glass.told() == ["Time's up"]


@pytest.mark.serial  # a timer of 5 s on the wall clock, and two starts inside it
def test_opened_again_it_goes_on_and_rings_there(glass):
    _starts(glass, 5)
    _closed(glass)
    _opened(glass)
    assert [glass.s(k) for k in ("timing", "timer_for", "timer_text", "bar_is")] == ["true", "Eggs", "Boil them", "timer"]
    glass.until(lambda: _title() == "Timer" and glass.s("rung_is") == "up", 9)
    glass.rest(3)
    assert glass.told() == []


def test_a_service_that_was_ended_takes_it_up(glass):
    _starts(glass, 4)
    _closed(glass)
    S.SCHED.stop(glass.svc().pid)
    glass.rest(0.3)
    S.start_cart(glass.ws, next(c for c in glass.ws.carts.all if c["title"] == "Moy Home"))
    glass.until(lambda: glass.told() == ["Time's up"], 9)


def test_one_that_was_stopped_rings_nowhere(glass):
    _starts(glass, 2)
    glass.do("ACTS.timer_stop()")
    _closed(glass)
    glass.rest(4)
    assert glass.told() == []


def test_a_clock_that_is_set_ends_no_timer(glass, monkeypatch):
    """A console that begins without a network counts from the year 2000 till a time server answers."""
    now = wallclock._now
    monkeypatch.setattr(wallclock, "_now", lambda: now() - 27 * 365 * 86400)
    glass.rest(1)
    _starts(glass, 6)
    monkeypatch.setattr(wallclock, "_now", now)
    glass.rest(3.5)
    assert glass.s("timing") == "true" and glass.told() == [] and _title() == "Home"
    glass.until(lambda: _title() == "Timer" and glass.s("rung_is") == "up", 6)
