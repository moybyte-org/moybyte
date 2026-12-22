"""The packet references' slots (native/moy_net/moy_rxref.h): each is held by
one packet at a time, and a full pool says so."""

import ctypes
import random

import pytest

from runtime import net_binding as moy_net

N = 64


@pytest.fixture
def pool():
    try:
        lib = moy_net._lib()
    except ImportError as e:
        pytest.skip(str(e))
    words = (ctypes.c_uint32 * (N // 32))()
    lib.moy_net_host_rxref_init(words)
    return (lambda: lib.moy_net_host_rxref_take(words),
            lambda slot: lib.moy_net_host_rxref_give(words, slot))


def test_every_slot_is_given_once_and_then_none(pool):
    take, _ = pool
    assert sorted(take() for _ in range(N)) == list(range(N))
    assert take() == -1 and take() == -1


def test_packets_freed_out_of_order_never_share_a_slot(pool):
    take, give = pool
    rng = random.Random(389)
    held = set()
    for _ in range(5000):
        if held and rng.random() < 0.5:
            slot = rng.choice(sorted(held))
            held.remove(slot)
            give(slot)
        else:
            slot = take()
            assert (slot == -1) == (len(held) == N)
            if slot >= 0:
                assert slot not in held and 0 <= slot < N
                held.add(slot)
    for slot in held:
        give(slot)
    assert sorted(take() for _ in range(N)) == list(range(N))
