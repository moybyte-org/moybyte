"""A red test's reason is said as it happens, not at the end of the run."""

import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SUITE = '''
def test_one():
    print("the board said 7")
    got = 7
    assert got == 8, "what it is about"

def test_two():
    print("and the next one runs")
'''


def _run(tmp_path, *more):
    (tmp_path / "test_x.py").write_text(SUITE)
    env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "tests"), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "red_now", "-p", "no:cacheprovider",
                           "--rootdir", str(tmp_path), *more, str(tmp_path / "test_x.py")],
                          env=env, cwd=tmp_path, capture_output=True, text=True, timeout=60).stdout


def test_the_reason_comes_before_the_next_test(tmp_path):
    out = _run(tmp_path, "-vv")
    red = [line for line in out.splitlines() if line.startswith("RED | ")]
    assert "test_one (call)" in red[0] and "what it is about" in red[1]
    assert re.search(r"test_x\.py:5$", "\n".join(red), re.M) and red[-1] == "RED | the board said 7"
    assert out.index("RED | ") < out.index("test_two") < out.index("= FAILURES =")


def test_it_starts_a_line_of_its_own_among_the_dots(tmp_path):
    assert re.search(r"^RED \| .*test_one \(call\)$", _run(tmp_path), re.M)


def test_under_xdist_it_is_said_once(tmp_path):
    out = _run(tmp_path, "-p", "xdist", "-n", "2")
    assert out.count("test_one (call)") == 1, out


def test_a_preflight_step_passes_it_on_and_keeps_the_rest(tmp_path):
    with open(os.path.join(ROOT, "tools", "preflight.sh"), encoding="utf-8") as f:
        step = re.search(r"^step\(\) \{.*?^\}\n", f.read(), re.M | re.S).group(0)
    script = ("set -euo pipefail\nPY=false; fails=0; failed=(); lanes=(); lane_ms=()\n"
              "now_ms() { echo 0; }; dur() { echo 0s; }\n" + step +
              "red() { seen=1; echo plain; echo 'RED | why'; sleep 1; echo last; return 3; }\n"
              "step one red\nstep two true\necho \"fails=$fails seen=$seen lanes=${lanes[*]}\"\n")
    got = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
    assert got.returncode == 0, got.stderr
    lines = got.stdout.splitlines()
    assert lines[:3] == ["== one", "   ! why", "   FAIL  0s"], lines
    assert "   | plain" in lines and "   | last" in lines
    assert lines[-1] == "fails=1 seen=1 lanes=one two"
