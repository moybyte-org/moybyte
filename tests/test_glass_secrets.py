"""A failed on-glass check prints no password and no network's name
(tests/glass_secrets.py), whatever shape the failure has: each shape run by
pytest as a board pass runs the suite, its log and its JUnit file searched."""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SSID, PASSWORD = "HomeOfTests", "cor'rect h\"orse 9"
WIFI = json.dumps({"networks": [{"ssid": SSID, "password": PASSWORD}]})

CHECKS = '''
import json
import pytest
import zero_glass as Z
from glass_secrets import SecretBytes, bench_network, networks
WIFI = open(__file__ + ".json", "rb").read()

def _args(on, saved, secrets, steps):
    assert on in saved and False, "no move"

def test_a_check_s_arguments():
    saved = networks(WIFI)
    (ssid, pw), = saved.items()
    _args(ssid, saved, list(saved.values()), [{"type": "paste", "text": str(pw)}])

def test_an_assertion_s_values():
    saved = networks(WIFI)
    assert saved == {}

def test_the_password_itself_compared():
    (pw,) = networks(WIFI).values()
    assert pw == "another"

def test_a_file_compared():
    networks(WIFI)
    assert {"wifi.json": SecretBytes(WIFI)} == {"wifi.json": b""}

class Port:
    in_waiting = 0
    def write(self, data): raise OSError("gone while writing %r" % data)
    def flush(self): pass

def test_a_write_to_the_board_that_fails():
    networks(WIFI)
    Z.Repl(Port()).write("/moy/wifi.json", WIFI)

def test_a_join_that_fails():
    ssid, pw = bench_network()
    Z.Improv(Port()).join(ssid, pw)

def test_what_a_check_printed():
    (ssid, pw), = networks(WIFI).items()
    print("on", ssid, "with", str(pw), json.dumps(pw))
    raise ValueError("%s asks for %s" % (ssid, str(pw)))

def test_a_chain():
    (pw,) = networks(WIFI).values()
    try:
        raise KeyError(str(pw))
    except KeyError as e:
        raise RuntimeError("after " + str(pw)) from e

def test_a_skip():
    pytest.skip("not on " + next(iter(networks(WIFI))))

@pytest.fixture
def broken():
    (pw,) = networks(WIFI).values()
    raise RuntimeError(str(pw))

def test_a_fixture(broken):
    pass
'''


def test_no_failure_of_any_shape_prints_a_password_or_a_name(tmp_path):
    (tmp_path / "conftest.py").write_text(
        "from glass_secrets import pytest_runtest_makereport  # noqa: F401\n")
    (tmp_path / "test_x.py").write_text(CHECKS)
    (tmp_path / "test_x.py.json").write_text(WIFI)
    xml = tmp_path / "x.junit.xml"
    env = dict(os.environ, PYTHONPATH=HERE, MOYBYTE_BENCH_WIFI=str(tmp_path / "test_x.py.json"))
    env.pop("MOYBYTE_BENCH_SSID", None)
    out = subprocess.run(
        [sys.executable, "-m", "pytest", str(tmp_path), "-q", "-rs", "-l", "-p", "no:cacheprovider",
         "--rootdir", str(tmp_path), "--junitxml", str(xml)],
        env=env, capture_output=True, text=True, cwd=str(tmp_path))
    said = out.stdout + out.stderr
    assert "8 failed, 1 skipped, 1 error" in said, "the shapes did not all run"
    import html
    for text in (said, html.unescape(html.unescape(xml.read_text()))):
        assert "<password>" in text and "***" in text and "<network>" in text
        for v in (SSID, PASSWORD):
            for form in (v, json.dumps(v)[1:-1], repr(v)[1:-1], v.encode().hex(), v[:6], v[-6:]):
                assert form not in text, "a %s form of a value" % type(form).__name__


def test_the_suite_s_reports_pass_through_the_hook():
    with open(os.path.join(HERE, "glass", "conftest.py")) as f:
        assert "from glass_secrets import pytest_runtest_makereport" in f.read()
    for name in ("test_web.py", "test_journey.py"):
        with open(os.path.join(HERE, "glass", name)) as f:
            text = f.read()
        assert '.get("password")' not in text, "%s reads a saved network itself" % name
