"""`moybyte.house`: the console as a device in the house's Home Assistant, over
its driver (native/moy_net/moy_house.h, the module moy_http). Needs the
`house` permission; one program has it at a time.

docs/api_reference.md has its calls. A refusal is an OSError where Lua's calls
answer nil and why. The driver holds the radio for the program, and posts the
message "house" (moybyte.py's wakes) that `on` listens to."""

import moy_http as _N
import devices as _D
import moybyte as _moybyte

STATES = ("closed", "unpaired", "away", "here", "old")
PLAY = ("idle", "playing", "paused")
_on = {}                         # {pid: its wake}
_LINE = 1600                    # moy_house.h's MOY_HOUSE_LINE
_FLAGS = ("on", "announce")
_NUMBERS = ("to", "level")


def open(speaker=True, screen=True, message=True):  # noqa: A001 -- the verb's name
    p = _D.need("house")
    _moybyte.WAKES.queue(p)             # whose app the kernel reads the pairing's by
    _D.check(_N.house_open(p, bool(speaker) | bool(screen) << 1 | bool(message) << 2))
    return True


def close():
    p = _D.pid()
    _off(p)
    _N.house_close(p)


def state():
    st = _N.house_state(_D.need("house"))
    return STATES[st if st > 0 else 0]


def on(fn):
    """fn() whenever a wish waits or the state moved, until close()."""
    p = _D.need("house")
    _off(p)
    _on[p] = _moybyte.WAKES.on("house", lambda sender, *_a: fn() if sender == "system" else None)
    _moybyte.after(1, lambda: fn() if p in _on else None)       # what waits from before it


def _off(p):
    if p in _on:
        _moybyte.WAKES.cancel(_on.pop(p))


def pair():
    return _moybyte._house_pair()


def _text(v):
    """A word's text, each %xx its byte."""
    if "%" not in v:
        return v
    parts = v.encode().split(b"%")
    out = bytearray(parts[0])
    for p in parts[1:]:
        out.append(int(p[:2], 16))
        out.extend(p[2:])
    return str(out, "utf-8")


def read():
    """The next wish, a dict; None for none."""
    buf = bytearray(_LINE)
    n = _D.check(_N.house_read(_D.need("house"), buf))
    if not n:
        return None
    got = {}
    for w in str(buf[:n], "utf-8").split(" "):
        k, _, v = w.partition("=")
        got[k] = v == "1" if k in _FLAGS else int(v) if k in _NUMBERS else _text(v)
    return got


def set(play=None, volume=None, muted=None, on=None, level=None):  # noqa: A001 -- the verb's name
    p = -1 if play is None else PLAY.index(play) + 1 if play in PLAY else 0     # 0 is refused
    n = [-1 if v is None else int(v) for v in (volume, muted, on, level)]
    _D.check(_N.house_say(_D.need("house"), p, *n))
    return True


def present():
    return (hasattr(_N, "house_open") and _D.console is not None
            and getattr(_D.console, "wifi", None) is not None)


def sweep(pid):
    _on.pop(pid, None)                  # (its wakes go with it)
    if hasattr(_N, "house_close"):
        _N.house_close(pid)
