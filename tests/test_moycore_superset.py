"""The superset names a Lua run answers in C (native/moycore/moycore_superset.h).

col is moybyte's, outside libmoy's verb table, and a Lua run used to reach it
through a trampoline into the cart's Python namespace: a crossing on every
frame that asked for a colour by name. It is C now, on the boards and the host
alike, and these pin the C to the Python body it replaced (runtime/shell/
chrome.py's color) value for value; and touch(i), libmoy's, to the snapshot
the host hook reads.
"""

import pytest

from runtime import host_canvas
from runtime import lua_binding as lb
from runtime.chrome import color

pytestmark = pytest.mark.skipif(not lb.HostLuaRun.available(),
                                reason="no host Lua binding")


@pytest.fixture
def run():
    canvas = host_canvas.make_canvas(64, 48)
    r = lb.HostLuaRun(canvas._buf, 64, 48, wire=canvas._wire)
    yield r
    r.close()


def _ask(run, expr):
    err = run.exec("R = %s" % expr, "@probe")
    assert err is None, err
    return run.get_global("R")


@pytest.mark.parametrize("arg,py", [
    ('"red"', "red"), ('"peach"', "peach"), ('"black"', "black"),
    ('"no_such_colour"', "no_such_colour"), ("12", 12), ("70", 70), ("-1", -1),
    ("3.9", 3.9), ("-3.9", -3.9), ("true", True), ("false", False),
])
def test_col_answers_what_the_python_tier_answers(run, arg, py):
    assert _ask(run, "col(%s)" % arg) == color(py)


def test_col_of_nothing_is_an_error_as_the_trampoline_raised(run):
    err = run.exec("col(nil)", "@probe")
    assert err and "col" in err


def test_touch_reads_each_slot_from_the_snapshot(run):
    """touch(i) is libmoy's (moy-spec SPEC.md 7.3) over moycore_run.c's
    host hook: touch(0) the pointer's three words, touch(1)..touch(4) the
    run's slots at SNAP_SLOT, three words each, nil where the flags are 0."""
    err = run.exec("function probe(i) X, Y, T, H = touch(i) end", "@probe")
    assert err is None, err

    def ask(i):
        assert run.exec("probe(%d)" % i, "@probe") is None
        if run.exec("assert(X == nil)", "@probe") is None:
            return None
        return (run.get_global("X"), run.get_global("Y"),
                run.exec("assert(T)", "@probe") is None, run.exec("assert(H)", "@probe") is None)

    assert [ask(i) for i in range(6)] == [None] * 6
    run.snap[lb.SNAP_TOUCH_X], run.snap[lb.SNAP_TOUCH_Y] = 21, 34
    run.snap[lb.SNAP_TOUCH_DOWN] = 1 | 2 | 4
    k = lb.SNAP_SLOT + 3                               # slot 2
    run.snap[k], run.snap[k + 1], run.snap[k + 2] = 70, 80, 1 | 2
    assert ask(0) == (21, 34, True, True)
    assert ask(1) is None
    assert ask(2) == (70, 80, False, True)
    assert ask(5) is None and ask(-1) is None
