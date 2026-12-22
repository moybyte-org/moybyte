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
