"""The station's join (moy_net.h, THE JOIN): an address counts only on the
network that was asked for, with the password it was asked with."""

import ctypes

import pytest

from runtime import net_binding as moy_net


class Join:
    def __init__(self, lib):
        self.lib = lib
        self.j = ctypes.create_string_buffer(lib.moy_net_host_join_size())

    def ask(self, ssid, fresh=True):
        self.lib.moy_net_host_join_ask(self.j, ssid, fresh)

    def on(self, ssid):
        """The driver's STA_CONNECTED: whether the station may stay."""
        return bool(self.lib.moy_net_host_join_on(self.j, ssid, len(ssid)))

    def lost(self):
        self.lib.moy_net_host_join_lost(self.j)

    def drop(self):
        self.lib.moy_net_host_join_drop(self.j)

    def address(self):
        """The driver's GOT_IP: whether it is the asked network's."""
        return bool(self.lib.moy_net_host_join_right(self.j))


@pytest.fixture
def join():
    try:
        return Join(moy_net._lib())
    except ImportError as e:
        pytest.skip(str(e))


def test_the_asked_network_counts(join):
    join.ask(b"home")
    assert not join.address()
    assert join.on(b"home") and join.address()
    join.lost()
    assert not join.address()
    assert join.on(b"home") and join.address()          # the retry


def test_a_companion_on_its_own_network_is_no_join(join):
    join.ask(b"no-such-net")
    assert not join.on(b"home")
    assert not join.address()


def test_a_network_joined_with_nothing_asked_is_left(join):
    assert not join.on(b"home") and not join.address()
    join.ask(b"home")
    join.drop()
    assert not join.on(b"home") and not join.address()


def test_an_older_association_does_not_answer_a_new_ask(join):
    """The same network with another password: the address the old association
    still delivers says nothing about the new password."""
    join.ask(b"home")
    assert join.on(b"home")
    join.ask(b"home")
    assert not join.address()


def test_the_same_ask_again_is_answered_by_the_join_under_way(join):
    """A companion joins its last network by itself at its start; asked for
    that one with the same password, its association stands."""
    assert not join.on(b"home")
    join.ask(b"home", fresh=False)
    assert join.address()


@pytest.mark.parametrize("asked, on", [
    (b"home", b"home2"), (b"home2", b"home"), (b"home", b"HOME"),
    (b"n" * 32, b"n" * 31), (b"home", b"")])
def test_a_name_must_match_whole(join, asked, on):
    join.ask(asked)
    assert not join.on(on) and not join.address()


def test_the_longest_name_matches(join):
    join.ask(b"n" * 32)
    assert join.on(b"n" * 32) and join.address()


def test_the_first_half_minute_of_an_ask_loses_no_try_to_a_growing_pause(join):
    """A scan that misses takes 2.4 s, and a request waits 30 s for the link:
    a doubling pause left it six tries, two of them after 17 s."""
    at, tries = 0, 0
    while at + 2400 <= 30000:
        tries += 1
        at += 2400
        at += join.lib.moy_net_host_wifi_pause(at, 0)
    assert tries >= 10


def test_an_absent_network_is_asked_for_less_and_less(join):
    assert [join.lib.moy_net_host_wifi_pause(60000, n) for n in range(7)] == [
        500, 1000, 2000, 4000, 8000, 8000, 8000]


# -- which access point (moy_net.h's moy_wifi_near_t) ------------------------------

SWEEP, A, B = 0, 0xA1, 0xB2
MIN = 60000
NO_AP, LEFT, BEACON, REFUSED = 201, 8, 200, 2


class Near:
    def __init__(self, lib):
        self.lib, self.now = lib, 1000
        self.n = ctypes.create_string_buffer(lib.moy_net_host_near_size())

    def ask(self, same=True):
        self.lib.moy_net_host_near_ask(self.n, same, ctypes.c_uint32(self.now))

    def goes(self, match=False):
        """The next attempt: a sweep, or the access point it goes to."""
        return self.lib.moy_net_host_near_next(self.n, match)

    def joined(self, ap):
        self.lib.moy_net_host_near_joined(self.n, bytes([2, 0, 0, 0, 0, ap]), 6,
                                          ctypes.c_uint32(self.now))

    def lost(self, why, ap, was=False):
        self.lib.moy_net_host_near_lost(self.n, was, why, bytes([2, 0, 0, 0, 0, ap] if ap else 6))


@pytest.fixture
def near():
    try:
        n = Near(moy_net._lib())
    except ImportError as e:
        pytest.skip(str(e))
    n.ask(same=False)
    assert n.goes() == SWEEP        # nothing joined yet
    n.joined(A)
    return n


def test_the_strongest_is_looked_for_at_the_first_join_and_after_a_loss(near):
    near.lost(BEACON, A, was=True)
    assert near.goes() == SWEEP
    near.lost(NO_AP, 0)
    assert near.goes() == SWEEP
    near.joined(B)
    near.ask()
    assert near.goes() == B


def test_a_quick_ask_again_goes_to_the_last_one_until_the_sweep_is_old(near):
    for _ in range(3):
        near.now += 3 * MIN
        near.ask()
        assert near.goes() == A     # 3, 6 and 9 min after the sweep
        near.joined(A)              # no sweep: the age counts on
    near.now += 2 * MIN
    near.ask()
    assert near.goes() == SWEEP
    near.joined(B)
    near.ask()
    assert near.goes() == B
    near.ask(same=False)            # another network
    assert near.goes() == SWEEP


def test_the_last_one_gone_costs_one_attempt(near):
    near.ask()
    assert near.goes() == A
    near.lost(NO_AP, 0)
    assert near.goes() == SWEEP
    near.joined(B)
    near.ask()
    assert near.goes() == B
    near.lib.moy_net_host_near_stalled(near.n)      # joined, and no address came
    assert near.goes() == SWEEP


def test_a_sweeps_pick_that_refuses_is_asked_once_more_then_swept_for(near):
    near.lost(BEACON, A, was=True)
    assert near.goes() == SWEEP
    near.lost(REFUSED, B)
    assert near.goes() == B
    near.lost(REFUSED, B)
    assert near.goes() == SWEEP


def test_the_stations_own_leave_changes_nothing(near):
    near.ask()
    assert near.goes() == A
    near.lost(LEFT, A)
    assert near.goes() == A
    near.ask(same=False)
    assert near.goes() == SWEEP
    near.lost(LEFT, A)
    assert near.goes() == SWEEP


def test_a_match_keeps_the_station_on_its_access_point(near):
    """The ESP-NOW link stands on the station's channel, so while it is up no
    loss, refusal or old sweep sends the station to another access point."""
    near.now += 30 * MIN
    near.ask()
    assert near.goes(match=True) == A
    near.lost(BEACON, A, was=True)
    for why in (NO_AP, REFUSED, NO_AP):
        assert near.goes(match=True) == A
        near.lost(why, A)
    assert near.goes(match=False) == SWEEP          # the match over
