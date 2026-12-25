"""`moybyte.mic`: the `mic` device API's face (docs/os_2026-11/hardware.md
sections 1 and 4) over its driver (native/moy_audio/moy_mic.h, the module
moy_mic). Needs the `mic` permission; one process holds the microphone at a
time.

docs/api_reference.md has its calls.

While a process holds it the console shows the recording indicator, kernel
chrome over everything (`devices.MIC`, the shell's `rec` overlay; the
kernel's own over a run it drives).

The holder's end (exit, crash, kill, a run's end) lets it go through
`moybyte.ENDS`. The host has a microphone only under its stand-in
(runtime/host/mic_sim.py)."""

try:
    import moy_mic as _N
except ImportError:  # host, or a console whose image has no audio
    _N = None
if _N is None:
    try:
        from runtime import moy_mic as _N
    except ImportError:  # a console whose image has no audio: no microphone
        _N = None

import devices as _D


def _held():
    _D.MIC[0] = _N.owner()


def open():  # noqa: A001 -- the verb's name
    p = _D.need("mic")
    _D.check(_N.open(p))
    _held()
    return _N.rate()


def read(buf):
    """The next samples into `buf`: how many bytes, two a sample (the driver
    counts samples)."""
    p = _D.need("mic")
    if _N.owner() != p:
        _D.check(_N.open(p))
        _held()
    return _D.check(_N.read(p, buf)) * 2


def close():
    _N.close(_D.pid())
    _held()


def frame():
    """At the console's frame start: the holder as the lease table has it, so
    the indicator shows for a program that took the microphone by its handle,
    on a task of its own."""
    _held()


def _mine():
    return _N.owner() == _D.pid()


def rate():
    return _N.rate() if _mine() else None


def drops():
    return _N.drops() if _mine() else 0


def present():
    return _N is not None and bool(_N.present())


def sweep(pid):
    if _N is None:
        return 0
    n = _N.sweep(pid)
    _held()
    return n
