"""THE HUSH (native/moy_store/moy_vol.h): the saver begins no flash write while an edit is on its way
to the glass, for MOY_SAVE_HUSH_MS in all a save. The write door that asks is a board's (moy_kvfs.c)."""

import ctypes
import threading
import time

import moy_store
import pytest

from runtime import moy_store_binding


@pytest.fixture
def lib():
    L = moy_store_binding._lib()
    L.moy_store_hushed.restype = ctypes.c_bool
    moy_store.save_hush(0)
    L.moy_store_hush_new()
    yield L
    moy_store.save_hush(0)
    L.moy_store_hush_new()


def _waited(L, most=1.0):
    """How long a writer stands at the door, ms."""
    t = time.monotonic()
    while L.moy_store_hushed() and time.monotonic() - t < most:
        time.sleep(0.002)
    return (time.monotonic() - t) * 1000


def test_a_write_waits_for_the_edit_and_no_longer(lib):
    assert _waited(lib) < 20
    moy_store.save_hush(80)
    assert 60 <= _waited(lib) < 300
    moy_store.save_hush(5000)
    threading.Timer(0.05, moy_store.save_hush, (0,)).start()        # it is on the glass
    assert 30 <= _waited(lib) < 250


def test_a_save_waits_for_no_more_than_its_share_whatever_edits_come(lib):
    total = 0
    for _ in range(8):
        moy_store.save_hush(100)
        total += _waited(lib)
    assert 250 <= total < 420, total
    moy_store.save_hush(5000)
    assert _waited(lib) < 20            # this save writes on
    lib.moy_store_hush_new()
    moy_store.save_hush(60)
    assert _waited(lib) >= 40           # the next has its own
