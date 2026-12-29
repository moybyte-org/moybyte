"""The web server while a sign-in's phone has it (native/moy_net/moy_webhost.c,
THE SIGN-IN'S PHONE)."""

import socket

import pytest

import test_signin as S
from runtime.host import net_binding as nb
from test_moy_webhost import _exchange, _store, free_port, wh
from test_signin import lib  # noqa: F401 -- a fixture


class _At:
    def __init__(self, port):
        self.port = port

    def poll(self):
        nb.web_poll()


def _get(port, target, host):
    raw = "GET %s HTTP/1.1\r\nHost: %s\r\nOrigin: http://evil.example\r\n\r\n" % (target, host)
    return _exchange(_At(port), raw.encode()).decode("latin-1")


def test_a_server_that_was_off_listens_for_the_phone_alone_and_stops_with_it(lib):  # noqa: F811
    port = free_port()
    here = "127.0.0.1:%d" % port
    path = "/s/" + S.start(lib, here=here).split("/s/")[1]
    assert lib.moy_web_signin(port) == 0
    try:
        for target in ("/", "/sync", "/carts.json", "/loader.html", "/auth"):
            got = _get(port, target, here)
            assert " 404 " in got.split("\r\n")[0] and "Access-Control" not in got, target
        nb.web_start(0, "/nowhere", None, None, None, ())      # configure-only: it stays the phone's
        assert " 404 " in _get(port, "/sync", here).split("\r\n")[0]
        assert " 302 " in _get(port, path + "/go", here).split("\r\n")[0]
        lib.moy_signin_stop()
        nb.web_poll()
        assert not nb.web_state()[0]
        with pytest.raises(OSError):
            socket.create_connection(("127.0.0.1", port), timeout=5)
    finally:
        nb.web_stop()


def test_a_server_that_was_on_is_lent_and_comes_back(tmp_path, lib):  # noqa: F811
    h = wh.WebHost(str(_store(tmp_path)), port=free_port())
    h.start(ip="127.0.0.1")
    here = "127.0.0.1:%d" % h.port
    try:
        assert " 200 " in _get(h.port, "/sync", here).split("\r\n")[0]
        path = "/s/" + S.start(lib, here=here).split("/s/")[1]
        assert lib.moy_web_signin(h.port) == 0
        for target in ("/", "/sync", "/live", "/term", "/p000000000000/"):
            assert " 404 " in _get(h.port, target, here).split("\r\n")[0], target
        assert " 404 " in _get(h.port, path, "console.example").split("\r\n")[0]
        assert " 302 " in _get(h.port, path + "/go", here).split("\r\n")[0]
        nb._skew_clock(S.BACK_MS)
        assert " 200 " in _get(h.port, "/sync", here).split("\r\n")[0]
        assert " 404 " in _get(h.port, path, here).split("\r\n")[0]
    finally:
        h.stop()


def test_a_server_just_switched_off_is_the_phone_s_past_its_goodbye(tmp_path, lib):  # noqa: F811
    h = wh.WebHost(str(_store(tmp_path)), port=free_port())
    h.start(ip="127.0.0.1")
    here = "127.0.0.1:%d" % h.port
    try:
        nb.web_stop("off")
        assert " 503 " in _get(h.port, "/sync", here).split("\r\n")[0]
        path = "/s/" + S.start(lib, here=here).split("/s/")[1]
        assert lib.moy_web_signin(h.port) == 0
        nb._skew_clock(6000)
        nb.web_poll()
        assert " 302 " in _get(h.port, path + "/go", here).split("\r\n")[0]
        lib.moy_signin_stop()
        nb.web_poll()
        with pytest.raises(OSError):
            socket.create_connection(("127.0.0.1", h.port), timeout=5)
    finally:
        nb.web_stop()
