"""`moybyte.socket`: a WebSocket a program holds open, over its driver
(native/moy_net/moy_sock.h, the module moy_http). Needs the `http` permission.

docs/api_reference.md has its calls. A refusal is an OSError where Lua's calls
answer nil and why. The driver holds the radio for the socket's process, and
posts the message "socket" (moybyte.py's wakes) that `Socket.on` listens to."""

import moy_http as _N
import devices as _D
import moybyte as _moybyte
from dev_http import dial as _dial

CAP = 65536
EMSGSIZE = 90
# moy_sock.h's MOY_SOCK_W*, as moy_sock_why names them
WHY = ("", "network", "certificate", "refused", "server", "lost", "protocol", "memory", "signin")
_STATE = {_N.SOCK_OPENING: "opening", _N.SOCK_OPEN: "open", _N.SOCK_CLOSED: "closed"}


def _pair(st):
    """A driver's answer, or its refusal raised."""
    if isinstance(st, int):
        raise _D.error(-st)
    return st


class Socket:
    def __init__(self, h):
        self.h = h
        self._on = None

    def on(self, fn):
        """fn() whenever something arrived or the state moved, until close()."""
        if not self.h:
            raise OSError("closed")
        self._off()
        self._on = _moybyte.WAKES.on("socket", lambda *_a: fn() if self.h and _N.sock_news(self.h) > 0 else None)
        _N.sock_again(self.h)           # what came before it

    def _off(self):
        if self._on is not None:
            _moybyte.WAKES.cancel(self._on)
            self._on = None

    def state(self):
        """("opening" | "open" | "closed", why, number), why and the number
        said once it is closed."""
        if not self.h:
            return "closed", "", 0
        st, why, number = _pair(_N.sock_state(self.h))
        return _STATE[st], WHY[why], number

    def read(self):
        """The oldest message: a str, or bytes for a binary one; None for
        none. One past the cap is an OSError (EMSGSIZE), and gone."""
        kind, n = _pair(_N.sock_next(self.h))
        if kind == _N.SOCK_NONE:
            return None
        buf = bytearray(0 if kind == _N.SOCK_LONG else n)
        _D.check(_N.sock_read(self.h, buf))
        if kind == _N.SOCK_LONG:
            raise OSError(EMSGSIZE, "a message of %d bytes" % n)
        return bytes(buf) if kind == _N.SOCK_BINARY else str(buf, "utf-8")

    def send(self, text):
        _D.check(_N.sock_send(self.h, text.encode() if isinstance(text, str) else text))
        return True

    def close(self):
        self._off()
        if self.h:
            _N.sock_close(self.h)
            self.h = 0


def open(url, first="", cap=CAP, secret="", login=""):
    p = _D.need("http")
    text = first.encode() if isinstance(first, str) else first
    if secret:
        _moybyte.WAKES.queue(p)         # whose app the kernel reads the secret's by
    h = _D.check(_N.sock_open(p, str(url), len(text), int(cap), str(secret), str(login)))
    if text:
        _D.check(_N.sock_send(h, text))
    _dial()
    return Socket(h)


def present():
    return _N.sock_present() and _D.console is not None and getattr(_D.console, "wifi", None) is not None


def sweep(pid):
    _N.sock_sweep(pid)
