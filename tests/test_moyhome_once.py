"""Smoke, gas, water, a door bell and an alarm that went off are told exactly once, whatever stands in
front and whatever breaks meanwhile: a page of Moy Home's or a notification, never both and never
neither. It says nothing of how the window and its service share the work."""

import pytest

from runtime.system import scheduler as S
from test_moyhome_pages import _title
from test_moyhome_service import ALARM, BELL, SMOKE, Room, _iso, _its_time_runs  # noqa: F401

GAS, WATER = "binary_sensor.kitchen_gas", "binary_sensor.sink_leak"
WHAT = {"smoke": (SMOKE, "on"), "gas": (GAS, "on"), "water": (WATER, "on"), "alarm": (ALARM, "triggered"),
        "door": (BELL, None)}
# The window under Settings is in front and seen by nobody, and answers for the warning.
COVERED = pytest.mark.xfail(strict=True, reason="a page nobody sees counts as told")
PAGES = ("Warning", "Doorbell", "Someone is at the door")


class Told(Room):
    """...counting the pages that came up for it as well."""
    pages, was = 0, False

    def frame(self):
        Room.frame(self)
        up = self.ws.run.player is getattr(self, "window", None) and self.window.cart_error is None \
            and self.window.lua is not None and _title() in PAGES
        self.pages += up and not self.was
        self.was = up

    def happens(self, what):
        id_, state = WHAT[what]
        self.is_(id_, state or _iso())

    def times(self):
        return self.pages + len(self.told())

    def once(self):
        self.until(lambda: self.times() >= 1)
        self.rest(3.0)                      # (past the 1.5 s a window has to answer)
        assert self.times() == 1, (self.pages, self.told())


@pytest.fixture
def home(tmp_path):
    a = Told(tmp_path, leaks={GAS: "gas", WATER: "moisture"})
    yield a
    a.close()


def _app(a, title):
    return next(c for c in a.ws.carts.all if c["title"] == title)


def _open(a):
    pass


def _app_in_front(a):
    a.ws.notices.open_beside(_app(a, "Star Catcher"))
    a.rest(1.5)


def _settings_over(a):
    a.ws.open_settings()
    a.rest(1.5)


def _closed(a):
    a.ws.spine.exit_to_caller()
    a.rest(1.5)


def _service_restarted(a):
    _app_in_front(a)
    S.SCHED.stop(a.svc().pid)
    a.rest(0.3)
    S.start_cart(a.ws, _app(a, "Moy Home"))
    a.until(lambda: a.svc() is not None and a.lines() == 1)


def _service_restarted_with_the_window_open(a):
    pid = a.svc().pid if a.svc() is not None else None
    if pid is not None:
        S.SCHED.stop(pid)
    a.rest(0.3)
    S.start_cart(a.ws, _app(a, "Moy Home"))
    a.until(lambda: a.svc() is not None and a.lines() == 1)
    a.rest(1.0)


@pytest.mark.parametrize("what", sorted(WHAT))
@pytest.mark.parametrize("where", [_open, _app_in_front, pytest.param(_settings_over, marks=COVERED), _closed, _service_restarted,
                                   _service_restarted_with_the_window_open], ids=lambda f: getattr(f, "__name__", "")[1:])
def test_it_is_told_once(home, where, what):
    where(home)
    home.happens(what)
    home.once()


@pytest.mark.parametrize("where", [_open, _app_in_front, _closed], ids=lambda f: f.__name__[1:])
def test_what_happens_while_the_network_is_away_is_told_as_it_is_back(home, where):
    where(home)
    for c in list(home.home.on):
        c.s.shutdown(2)
    home.until(lambda: home.lines() == 0)
    home.happens("smoke")
    home.once()


def test_two_rings_are_two(home):
    _app_in_front(home)
    home.happens("door")
    home.until(lambda: home.times() == 1)
    home.rest(0.5)
    home.happens("door")
    home.until(lambda: home.times() == 2)


@pytest.mark.parametrize("what", ["smoke", "door"])
def test_one_over_before_the_next_look_is_told_all_the_same(home, what):
    """It came and went at once: an event is told, not only what still stands."""
    _app_in_front(home)
    home.happens(what)
    home.rest(0.1)
    if what == "smoke":
        home.is_(SMOKE, "off")
    home.once()
