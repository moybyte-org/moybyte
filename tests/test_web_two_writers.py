"""THE TWO WRITERS (native/moy_net/moy_webhost.c; moy_net.h): a console
serves its page with its own glass live, so what one side holds open is
read-only to the other. The board's opens are the VM's (moy_net.web_open),
the page's its POST /open; a batch op under a path the board holds is
refused "open on the board", and the board cannot take what the page
holds until the page lets it go or goes quiet."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "device"))

import moy_webhost as wh                                       # noqa: E402
from runtime import net_binding as nb                           # noqa: E402
from seal_client import split                                   # noqa: E402


@pytest.fixture(autouse=True)
def _kernel_host():
    nb._bake({})
    yield
    for p in ("carts/hop.moy", "carts/jump.moy", "files/Notes/a.txt"):
        nb.web_open(p, False)
    nb._skew_clock(20000)                    # the page's opens go quiet
    nb.web_stop()
    nb.web_events()


def _host(tmp_path):
    root = tmp_path / "carts"
    for name in ("hop.moy", "jump.moy"):
        (root / name).mkdir(parents=True)
        (root / name / "manifest.json").write_text('{"title": "%s", "main": "main.py"}' % name)
        (root / name / "main.py").write_text("x = 0\n")
    return wh.WebHost(str(root), port=0), root


def _json(resp):
    status, _h, body = split(resp)
    return status, json.loads(body)


def _sync(h, *ops):
    return _json(h.handle_http("POST", "/sync",
                               json.dumps({"v": 1, "ops": list(ops)}).encode()))


def test_a_page_write_into_what_the_board_edits_is_refused(tmp_path):
    h, root = _host(tmp_path)
    h.handle_http("GET", "/sync", b"")               # the host configured
    assert nb.web_open("carts/hop.moy", True)
    st, doc = _sync(h, {"p": "hop.moy/main.py", "t": "x = 1\n"},
                    {"p": "jump.moy/main.py", "t": "x = 2\n"})
    assert st == 200 and doc["ok"] == 1, doc
    assert doc["err"] == [[0, "open on the board"]], doc
    assert (root / "hop.moy" / "main.py").read_text() == "x = 0\n"
    assert (root / "jump.moy" / "main.py").read_text() == "x = 2\n"
    assert nb.web_open("carts/hop.moy", False)
    st, doc = _sync(h, {"p": "hop.moy/main.py", "t": "x = 3\n"})
    assert doc == {"ok": 1, "err": []}, doc


def test_the_board_cannot_take_what_the_page_holds_until_it_goes_quiet(tmp_path):
    h, _root = _host(tmp_path)
    st, doc = _json(h.handle_http("POST", "/open",
                                  json.dumps({"open": ["carts/hop.moy/main.py"]}).encode()))
    assert st == 200 and doc == {"board": [], "refused": []}, doc
    assert nb.web_opens() == ("carts/hop.moy/main.py",)
    assert not nb.web_open("carts/hop.moy", True)    # the folder holds the page's file
    assert nb.web_open("carts/jump.moy", True)
    st, doc = _json(h.handle_http("GET", "/open", b""))
    assert doc == {"board": ["carts/jump.moy"], "refused": []}, doc
    nb._skew_clock(15001)
    assert nb.web_opens() == ()
    assert nb.web_open("carts/hop.moy", True)


def test_the_page_is_refused_what_the_board_holds_and_keeps_the_rest(tmp_path):
    h, _root = _host(tmp_path)
    h.handle_http("GET", "/sync", b"")
    assert nb.web_open("carts/hop.moy", True)
    st, doc = _json(h.handle_http("POST", "/open", json.dumps(
        {"open": ["carts/hop.moy", "files/Notes/a.txt"]}).encode()))
    assert doc == {"board": ["carts/hop.moy"], "refused": ["carts/hop.moy"]}, doc
    assert nb.web_opens() == ("files/Notes/a.txt",)
    st, doc = _json(h.handle_http("POST", "/open", b'{"open": []}'))
    assert nb.web_opens() == ()


def test_a_bad_open_is_a_400(tmp_path):
    h, _root = _host(tmp_path)
    st, _doc = _json(h.handle_http("POST", "/open", b'{"open": "carts/hop.moy"}'))
    assert st == 400
