"""The ledger's caches as the shell holds them (native/moy_kernel/moy_mem.h,
THE CACHES; memory_budget.md 4.3): a canvas's `new_cache` layer, its `live`
flag, its holds, the drop epoch the frame gate reads, and the chaos lever."""

import pytest

from runtime import host_canvas
from runtime import moy_mem as mm


@pytest.fixture
def cv():
    host_canvas.install()
    c = host_canvas.make_system_canvas(320, 240)
    yield c
    mm.chaos(mm.CHAOS_OFF)
    import device_canvas
    device_canvas._SHORT[0] = 0


def test_a_cache_layer_draws_like_a_layer_while_live(cv):
    lay = cv.new_cache(64, 32, mm.SNAPSHOT)
    assert lay.live and (lay.w, lay.h) == (64, 32)
    lay.rect(0, 0, 8, 8, 7)
    cv.blit_strip(lay, 0, 0)
    lay.release()
    assert not lay.live


def test_a_refused_cache_layer_is_not_live_and_draws_nothing(cv):
    mm.chaos(mm.CHAOS_REFUSE)
    lay = cv.new_cache(64, 32, mm.SNAPSHOT)
    assert not lay.live
    lay.rect(0, 0, 8, 8, 7)                     # clipped: no pixels to write


def test_a_held_cache_layer_survives_the_chaos_and_an_unheld_one_does_not(cv):
    a = cv.new_cache(64, 32, mm.BACKDROP)
    b = cv.new_cache(64, 32, mm.BACKDROP)
    epoch = mm.epoch()
    mm.chaos(mm.CHAOS_DROP)
    with a.hold():
        cv.new_layer(8, 8).release()            # a take: every unheld cache drops
        assert a.live and not b.live
    assert mm.epoch() != epoch
    cv.new_layer(8, 8).release()
    assert not a.live


def test_a_layer_made_a_cache_where_it_stands_and_required_again(cv):
    lay = cv.new_layer(64, 32)
    assert lay.keep(mm.STAMP)
    assert lay.keep(-1)
    mm.chaos(mm.CHAOS_DROP)
    cv.new_layer(8, 8).release()
    assert lay.live, "required again: no drop reaches it"
    assert lay.keep(mm.STAMP)
    cv.new_layer(8, 8).release()
    assert not lay.live and not lay.keep(-1)


def test_a_dropped_cache_layer_draws_nothing_into_it_or_from_it(cv):
    lay = cv.new_cache(64, 32, mm.SNAPSHOT)
    lay.rect(0, 0, 64, 32, 7)
    mm.chaos(mm.CHAOS_DROP)
    cv.new_layer(8, 8).release()
    assert not lay.live
    lay.rect(0, 0, 8, 8, 9)
    cv.blit_strip(lay, 0, 0)
    cv.blit_strip_rect(lay, 0, 0, 0, 0, 64, 32)


def test_a_refused_size_is_not_asked_again_until_there_is_room_for_it(cv):
    """Refused, a size is refused again without a count, a line in the log or
    a layer's help; the room back, whatever gave it back, it is made. A
    refusal that outlived its reason left a console with megabytes free and
    every bar, frame and cover drawn without its cache."""
    refused = mm.stats()[9]
    mm.chaos(mm.CHAOS_REFUSE)
    assert not cv.new_cache(64, 32, mm.SNAPSHOT).live
    assert not cv.new_cache(64, 64, mm.SNAPSHOT).live, "as large or larger: not asked"
    assert not cv.cache_bytes(64 * 64 * 2, mm.SNAPSHOT).live
    cv.new_layer(8, 8).release()
    assert not cv.new_cache(64, 64, mm.SNAPSHOT).live, "a release alone is no room"
    assert mm.stats()[9] == refused + 1
    mm.chaos(mm.CHAOS_OFF)
    assert cv.new_cache(64, 64, mm.SNAPSHOT).live
    assert cv.cache_bytes(64 * 64 * 2, mm.SNAPSHOT).live
    assert mm.stats()[9] == refused + 1


def test_a_test_that_leaves_another_canvas_module_is_named(cv, monkeypatch):
    """The size a refused cache remembers (`device_canvas._SHORT`) is put back
    between tests through the module's name (conftest's
    `_ledger_caches_back`), and the host's canvas class is built once, from
    the module imported then. A test that leaves the name on another module
    fails at its teardown and the module goes back: a refusal otherwise
    outlives its test on the worker, and a chaos golden that refused a cover
    drew the next one's launcher with no covers."""
    import sys
    import types

    import conftest
    import device_canvas
    monkeypatch.setattr(conftest, "_CANVAS_MODULE", [device_canvas])
    for left in (types.ModuleType("device_canvas"), None):
        if left is None:
            del sys.modules["device_canvas"]
        else:
            sys.modules["device_canvas"] = left
        with pytest.raises(AssertionError, match="left sys.modules"):
            conftest._canvas_module_kept("tests/test_x.py::test_y")
        assert sys.modules["device_canvas"] is device_canvas
    conftest._canvas_module_kept("tests/test_x.py::test_y")
    assert type(cv).cache_bytes.__globals__["_SHORT"] is device_canvas._SHORT


def test_a_drop_reaches_the_canvas_whatever_name_imported_the_glass(cv):
    """The glass tells ONE callback that a buffer went
    (`moy_glass_on_gone`), and the binding that loads the library registers
    its own: a second module object of `glass_binding`, imported through
    its folder, took the word from the one whose canvases the shell draws
    on, and a dropped cache's canvas went on writing its freed pixels (a
    worker dead under the chaos goldens). The folder's name is the same
    module (`runtime.FlatFinder`)."""
    import ctypes

    from runtime import glass_binding
    from runtime.host import glass_binding as by_folder
    try:
        by_folder._lib()
        lay = cv.new_cache(64, 32, mm.BACKDROP)
        view = lay._buf
        mm.chaos(mm.CHAOS_DROP)
        cv.new_layer(8, 8).release()        # a take: the cache drops
        assert not lay.live
        assert len(lay._buf) == 2, "the canvas still draws into the dropped cache's pixels"
        with pytest.raises(ValueError):
            view[0]                         # released with its row
    finally:
        glass_binding._lib().moy_glass_on_gone(
            ctypes.cast(glass_binding._ON_GONE, ctypes.c_void_p))
    assert by_folder is glass_binding
