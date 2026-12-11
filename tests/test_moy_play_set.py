"""The running set in C (native/moy_play/moy_play.h, THE RUNNING SET): every
run the console holds is a row from its start to its end, the front is one of
them or none, and the OS log's current process is derived at every
transition -- the served run's, else the front's, else the shell's. A run's
end closes its row and sweeps what the kernel holds for it.

The transitions as the shell makes them (runtime/shell/procs.py): a run
starts in front, is minimised (detach), another starts, the first is
promoted, a background run is closed, the front run ends. And the guard that
the console keeps no copy of either: no Python attribute is assigned the
front's pid or the log's current one.
"""

import ast
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

P = pytest.importorskip("runtime.moy_play")
L = pytest.importorskip("runtime.moy_log")
N = pytest.importorskip("runtime.moy_lease")


@pytest.fixture
def spine():
    try:
        P.spine_reset()
    except (ImportError, RuntimeError) as exc:
        pytest.skip(str(exc))
    yield P
    P.spine_reset()


def test_the_front_and_the_current_process_follow_each_transition(spine):
    star = P.begin("star")
    assert P.spine() == ((star, P.AT_FRONT),)
    assert P.front_pid() == star == L.current()
    P.detach(star)                              # minimised: home is the shell's
    assert P.front_pid() == 0 and L.current() == L.SHELL
    brick = P.begin("brick")
    assert P.spine() == ((star, P.AT_BACK), (brick, P.AT_FRONT))
    assert L.current() == brick
    P.promote(star)                             # Switch to: brick goes back
    assert P.spine() == ((star, P.AT_FRONT), (brick, P.AT_BACK))
    assert L.current() == star
    P.close(brick)                              # a background run's close
    assert P.spine() == ((star, P.AT_FRONT),) and L.current() == star
    P.close(star)                               # the front run's end
    assert P.spine() == () and P.front_pid() == 0 and L.current() == L.SHELL


def test_a_served_run_is_current_for_its_call_alone(spine):
    a = P.begin("a")
    P.detach(a)
    b = P.begin("b")
    was = P.serve(a)
    assert was == 0 and L.current() == a and P.front_pid() == b
    P.close(a)                                  # its own quit, while served
    assert L.current() == b
    assert P.serve(was) == 0 and L.current() == b


def test_a_start_in_front_sends_a_run_still_there_back(spine):
    a = P.begin("a")
    b = P.begin("b")
    assert P.spine() == ((a, P.AT_BACK), (b, P.AT_FRONT))
    own = P.begin("wallpaper", P.AT_OWN)
    assert P.front_pid() == b and L.current() == b
    P.promote(0)
    assert P.front_pid() == 0 and L.current() == L.SHELL
    assert dict(P.spine())[own] == P.AT_OWN


def test_a_runs_end_drops_its_leases_and_no_other_process(spine):
    import sys
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import board_config
    from runtime import leases
    from runtime.host import lease_sim
    leases.stand_in(lease_sim, board_config.lease_spec(
        os.path.join(ROOT, "firmware", "esp32_p4_wifi6_touch_lcd_7b")))
    lease_sim.reset()
    try:
        a = P.begin("a")
        b = P.begin("b", P.AT_BACK)
        ha = N.take(a, N.GPIO, 0, (4,))
        hb = N.take(b, N.GPIO, 0, (5,))
        P.close(a)
        assert N.leases() == [hb] and not N.live(ha)
        P.close(L.SHELL)                        # the shell never ends
        assert P.spine() == ((b, P.AT_BACK),) and N.leases() == [hb]
    finally:
        N.reset()
        leases.stand_in(None, None)


# -- the guard: the console holds no copy -------------------------------------------

RUNTIME = os.path.join(ROOT, "runtime")
LOG_NAMES = ("_L", "L", "moy_log", "_moy_log")       # how runtime/ imports moy_log


def _reads_the_spine(node):
    """A call of moy_log's current() or the running set's front_pid()."""
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return False
    f = node.func
    if f.attr == "front_pid":
        return True
    return f.attr == "current" and not node.args and isinstance(f.value, ast.Name) \
        and f.value.id in LOG_NAMES


def test_no_python_attribute_holds_the_front_or_the_current_process():
    """The front run and the current process are C's (moy_play.h): a Python
    attribute assigned either is the copy whose drift was the
    current-process bug (4eb43f4c2). A local saved and put back around one
    call is a scope, not a copy."""
    bad = []
    for dirpath, _dirs, files in os.walk(RUNTIME):
        if os.sep + "host" in dirpath:
            continue
        for f in files:
            if not f.endswith(".py"):
                continue
            path = os.path.join(dirpath, f)
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), path)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Assign):
                    continue
                if not any(isinstance(t, ast.Attribute) for t in node.targets):
                    continue
                if any(_reads_the_spine(n) for n in ast.walk(node.value)):
                    bad.append("%s:%d" % (os.path.relpath(path, ROOT), node.lineno))
    assert bad == []


def test_the_shell_sets_no_front_and_begins_no_process_of_its_own():
    """Procs, the Player and the OS log's Python half move the front and a
    run's process through moy_play's verbs alone."""
    for rel in ("runtime/shell/procs.py", "runtime/run/player.py",
                "runtime/run/player_pace.py", "runtime/system/os_log.py",
                "runtime/run/elf_run.py"):
        with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
            tree = ast.parse(fh.read(), rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                f = node.func
                on_log = isinstance(f.value, ast.Name) and f.value.id in LOG_NAMES
                assert not (on_log and (f.attr == "spawn" or f.attr == "current" and node.args)), \
                    "%s:%d" % (rel, node.lineno)
            if isinstance(node, ast.FunctionDef) and rel.endswith("os_log.py"):
                assert node.name not in ("begin", "end"), rel
