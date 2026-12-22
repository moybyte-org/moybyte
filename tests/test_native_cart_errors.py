"""A Python cart's error under the native emitter, on a real MicroPython.

A board compiles a Python cart's top-level functions native
(`player_fit._nativize`), and stock native code neither checks a local is
bound nor adds its frames to a traceback: a function that `+=`s a global it
did not declare read a NULL object and faulted the whole console, and every
error in a cart function named no line on the board. tools/patch_native_lines.py
makes both raise and name their line as bytecode does; this runs the cart the
Player runs, nativized, under `make unix-micropython`'s VM, which carries that
patch as every board image does.
"""

import subprocess
import sys
from pathlib import Path

import pytest

import unix_mp
from runtime import player_fit

ROOT = Path(__file__).resolve().parent.parent

# The cart's frames, as the Player calls them, the traceback printed as
# sys.print_exception prints it (what player_fit._exc_cart_line reads on a
# board), then proof the VM is still there.
DRIVER = """
import sys
src = open(sys.argv[1]).read()
ns = {"cls": lambda c: None}
exec(compile(src, "<cart>", "exec"), ns)
try:
    for _ in range(3):
        ns["_update"](1 / 30)
        ns["_draw"]()
    print("RAN")
except Exception as e:
    sys.print_exception(e)
print("ALIVE")
"""


def _run_native(tmp_path, cart):
    """The cart's main.py, nativized as the Player nativizes it, run under the
    desktop MicroPython: (its output, the line map the Player keeps)."""
    exe = unix_mp.require_unix_mp(why="the native emitter's errors")
    src = (ROOT / "tests" / "fixtures" / "cart_errors" / cart / "main.py").read_text()
    native, ins = player_fit._nativize(src)
    (tmp_path / "cart.py").write_text(native)
    (tmp_path / "driver.py").write_text(DRIVER)
    r = subprocess.run([exe, "driver.py", "cart.py"], cwd=str(tmp_path),
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, "the VM died (%d): %s%s" % (r.returncode, r.stdout, r.stderr)
    return r.stdout, ins


def _kid_line(out, ins):
    """The deepest `<cart>` line of a printed traceback, mapped back to the
    kid's source as the Player maps it (`Player._map_crash_line`)."""
    line = None
    for ln in out.splitlines():
        if '"<cart>"' in ln and "line " in ln:
            line = int(ln.split("line ")[1].split(",")[0])
    assert line is not None, out
    return line - sum(1 for pos in ins if pos <= line)


def test_an_unbound_local_raises_and_names_its_line(tmp_path):
    out, ins = _run_native(tmp_path, "unbound.moy")
    assert "ALIVE" in out and "RAN" not in out, out
    assert "NameError: local variable referenced before assignment" in out, out
    assert _kid_line(out, ins) == 7, out          # `ballx += 1`, in step()


def test_an_error_in_a_native_function_names_its_line(tmp_path):
    out, ins = _run_native(tmp_path, "unbound.moy")
    frames = [ln.strip() for ln in out.splitlines() if '"<cart>"' in ln]
    assert [f.rsplit(" ", 1)[-1] for f in frames] == ["_update", "step"], out


if __name__ == "__main__":
    sys.exit(pytest.main([__file__]))



def test_a_recursion_that_never_stops_is_said_in_plain_words():
    """The error panel's line for a runaway recursion, from the board's
    RuntimeError and the host's RecursionError alike; any other error keeps
    its type and message."""
    from runtime import widgets

    def again():
        again()

    with pytest.raises(RecursionError) as err:
        again()
    said = "The program called itself too many times"
    assert widgets._err_text(err.value) == said
    assert widgets._err_text(RuntimeError("maximum recursion depth exceeded")) == said
    assert widgets._err_text(RuntimeError("stale run")) == "RuntimeError: stale run"
