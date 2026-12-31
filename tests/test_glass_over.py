"""A run of the on-glass suite that can't go on ends with one failure, and
every check after it is counted as not run (tests/glass_over.py,
`on_glass.ready`, tools/suite_counts.py): pytest itself, on a console that is
only a class."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))
import suite_counts  # noqa: E402

CONFTEST = '''
import pytest
import board as tool
import glass_over, on_glass

pytest_plugins = ["glass_over"]
DESK = {"stack": ["launcher", "desk"], "desk": True, "order": []}
APP = {"stack": ["launcher", "desk", "desktop"], "desk": True, "order": ["desktop"]}

class Console:
    """`at` its state, None where it says nothing. `by_hand` and `by_start`:
    where each way back takes it."""
    expect_board, closed = "p4", False
    def __init__(self):
        self.at, self.by_hand, self.by_start, self.did = DESK, DESK, DESK, []
        self.lost, self.adrift = False, None
    def state(self, keys=None, timeout=0):
        assert not self.closed
        if self.at is None:
            raise RuntimeError("no STATE reply")
        return self.at
    def cmd(self, line, wait_for=None, timeout=0):
        return self.at and "STATE {}"
    def start(self):
        self.did.append("start")
        self.at, self.adrift = self.by_start, None
    def close(self):
        self.closed = True

def by_hand(b, a):
    b.did.append("desk")
    b.at = b.by_hand
tool.cmd_desk = by_hand

@pytest.fixture(scope="session")
def board():
    b = Console()
    yield b
    assert b.lost or b.at == DESK, "the session's end met a console away from its desk"

@pytest.fixture(autouse=True)
def left_as_found(request):
    if "board" not in request.fixturenames:
        yield
        return
    b = request.getfixturevalue("board")
    on_glass.ready(b, b.start)
    yield
'''


@pytest.fixture
def run(tmp_path):
    """The checks `text` under the plugin: (what pytest said, its exit code, the pass's counts)."""
    def go(text):
        (tmp_path / "conftest.py").write_text(CONFTEST)
        (tmp_path / "test_x.py").write_text("import pytest\nfrom conftest import APP, DESK\n" + text)
        xml = tmp_path / "x.junit.xml"
        env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(HERE), str(HERE.parent / "tools"))))
        out = subprocess.run(
            [sys.executable, "-m", "pytest", str(tmp_path), "-q", "-rs", "-p", "no:cacheprovider",
             "--rootdir", str(tmp_path), "--junitxml", str(xml)],
            env=env, capture_output=True, text=True, cwd=str(tmp_path))
        return out.stdout + out.stderr, out.returncode, suite_counts.junit_counts(str(xml))
    return go


CHECKS = "".join("def test_%s(board): pass\n" % c for c in "cdefgh")


def test_a_console_found_in_an_app_is_taken_to_its_desk_and_it_is_said(run):
    said, rc, got = run("def test_a(board): board.at = APP\n"
                        "def test_b(board): assert board.at == DESK and board.did == ['desk']\n" + CHECKS)
    assert (rc, got.passed, got.failed, got.not_run) == (0, 8, 0, 0), said
    assert len(got.brought) == 1 and got.brought[0].startswith("before test_b") and "'desktop'" in got.brought[0]


def test_the_launcher_a_game_was_left_to_is_no_app(run):
    said, rc, got = run("LEFT = {'stack': ['launcher'], 'desk': False, 'order': []}\n"
                        "def test_a(board): board.at = LEFT\n"
                        "def test_b(board): assert board.at == LEFT and not board.did\n"
                        "def test_c(board): board.at = DESK\n")
    assert (rc, got.passed, got.brought) == (0, 3, []), said


@pytest.mark.parametrize("lost", ["board.at, board.by_hand = APP, APP", "board.at = None",
                                  "board.adrift = 'a start that ended nowhere'"])
def test_where_its_desk_is_not_a_tap_away_one_start_brings_it_back(run, lost):
    said, rc, got = run("def test_a(board): %s\n"
                        "def test_b(board): assert board.at == DESK and board.did[-1] == 'start'\n" % lost
                        + "def test_z(board): assert board.did.count('start') == 1\n")
    assert (rc, got.passed, got.failed, len(got.brought)) == (0, 3, 0, 1), said


@pytest.mark.parametrize("gone", ["board.at = board.by_start = None",
                                  "board.at = board.by_hand = board.by_start = APP"])
def test_a_console_that_does_not_come_back_ends_the_run_with_one_failure(run, gone):
    said, rc, got = run("def test_a(board): %s\n" % gone + "def test_b(board): pass\n" + CHECKS)
    assert rc == suite_counts.ENDED, said
    assert (got.passed, got.failing, got.not_run, got.skipped) == (1, ["test_b"], 6, 0), said
    assert "did not bring it back" in got.ended and "did not bring it back" in said


def test_a_fixture_the_checks_share_fails_once(run):
    """The kitchen's two runs of 30 December: the session did not start, and 254 checks said so."""
    said, rc, got = run("@pytest.fixture(scope='module')\n"
                        "def rom(): raise RuntimeError('no such game')\n"
                        "def test_a(rom): pass\ndef test_b(rom): pass\ndef test_c(rom): pass\n"
                        "def test_d(board): pass\n")
    assert (rc, got.passed, got.failing, got.not_run) == (1, 1, ["test_a"], 2), said
    assert "test_a" in got.ended and said.count("no such game") <= 3, said


def test_a_check_and_its_fixture_failing_are_one_check_and_two_errors_two(run):
    said, _rc, got = run("@pytest.fixture\ndef f():\n    yield\n    raise RuntimeError('at its end')\n"
                         "def test_a(f): assert False\n"
                         "def test_b(f): pass\n")
    assert (got.passed, got.failed, got.failing) == (0, 2, ["test_a", "test_b"]), said


def test_what_a_fixture_s_end_meets_on_a_console_that_is_gone_is_no_second_failure(run):
    said, _rc, got = run("@pytest.fixture(scope='module')\n"
                         "def shelf(board):\n    yield\n    board.state()\n"
                         "def test_a(board, shelf): board.at = board.by_start = None\n"
                         "def test_b(board): pass\ndef test_c(board): pass\n")
    assert (got.passed, got.failing, got.not_run) == (1, ["test_b"], 1), said
    assert "after the run's end" in said, "what the fixture met is said nowhere"
