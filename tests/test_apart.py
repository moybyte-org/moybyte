"""tests/apart.py: a marked file's tests each start from a process that ran
none, and are told as any others are."""

import os
import re
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))

CONFTEST = """
import sys
sys.path.insert(0, %r)
from apart import pytest_runtest_protocol, pytest_sessionfinish


def pytest_configure(config):
    config.addinivalue_line("markers", "apart: a process of its own")
""" % HERE

BEFORE = """
import sys


def test_leaves_something():
    sys.left = ["by another file"]
"""

MARKED = """
import os, signal, sys
import pytest

pytestmark = pytest.mark.apart


@pytest.mark.parametrize("n", [0, 1])
def test_starts_clean(n):
    assert not hasattr(sys, "left")
    sys.left = [n]


def test_goes_red():
    held = {"field": 2}
    assert held["field"] == 1, "the field it names"


def test_skips():
    pytest.skip("for a reason")


def test_dies():
    os.write(2, b"its last words")
    os.kill(os.getpid(), signal.SIGABRT)


def test_after_it():
    assert not hasattr(sys, "left")
"""


@pytest.mark.parametrize("workers", [(), ("-p", "xdist", "-n", "2")], ids=["alone", "xdist"])
def test_a_marked_files_tests_run_apart(tmp_path, workers):
    for name, text in (("conftest.py", CONFTEST), ("test_a.py", BEFORE), ("test_b.py", MARKED)):
        (tmp_path / name).write_text(text)
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "-v", "-rfs", "--rootdir=%s" % tmp_path,
         "--basetemp=%s" % (tmp_path / "t"), *workers, str(tmp_path)],
        cwd=tmp_path, env=env, capture_output=True, text=True).stdout
    assert re.search(r"2 failed, 4 passed, 1 skipped in", out), out
    assert "FAILED test_b.py::test_goes_red - AssertionError: the field it names" in out, out
    assert "FAILED test_b.py::test_dies" in out and "ended by SIGABRT" in out, out
    assert "its last words" in out and "for a reason" in out, out
