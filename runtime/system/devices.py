"""The device APIs (docs/os_2026-11/hardware.md sections 1 and 4): what a
board's `class` rows name, each a C driver with a Python face, reached as
`moybyte.http`, `moybyte.socket`, `moybyte.mic`, `moybyte.lora`, `moybyte.ble`,
`moybyte.usb`, `moybyte.midi`, `moybyte.camera`, `moybyte.leds` and `moybyte.house`; and the media service's
face, `moybyte.media` (hardware.md section 3).

  api(name)       the face of device API `name` ("http", "mic", "lora",
                  "ble", "usb", "midi", "camera", "media", "leds", "house"; "socket", under
                  `http`'s permission), or None where this console has not the class
  present(name)   whether it has
  apis()          the device APIs this console has, as the permission
                  table's `needs` names them (runtime/shell/app_perms.py),
                  RELAYED among them
  RELAYED         the device APIs this console's board relays to it over the
                  live socket (the browser console a Zero serves:
                  firmware/web_runner/web_boot.py's live_kinds): a program
                  reaches them through the kernel's handle table
                  (moybyte.dev_*: a Lua or compiled program), never a face

Each face checks its permission against the calling process's grants (the
`grants` hook: the console's Procs.granted; the shell, pid 1, is not gated),
refusing with OSError(EPERM) naming it, and keeps what a process opened as
that process's: `moybyte.ENDS` sweeps it when the process ends (exit, crash,
kill, a run's end), in C first, then its Python state.

A face is imported on first ask, so a console pays nothing for an API no
process uses. The host has `http` over the real client and the others where a
stand-in is installed (runtime/host/*_sim.py, a face's `stand_in`)."""

try:
    import moy_log as _L
except ImportError:  # pragma: no cover - an image without the kernel
    _L = None

import moybyte as _moybyte

EPERM, EBADF, ENODEV, EBUSY, EINVAL = 1, 9, 19, 16, 22
SHELL = 1
# The device APIs; each face checks the permission of its own name.
NAMES = ("http", "socket", "mic", "lora", "ble", "usb", "midi", "camera", "media", "leds",
         "house")

# fn(pid) -> the granted permissions, None for an ungated process: the
# console's Procs.granted. None: nothing is gated (a bare host).
grants = None
# fn(pid) -> the cart process `pid` runs (the console's Procs.who), None
# where it runs none; None: no console to ask.
cart_of = None
# The console (its wifi_hold/wifi_release and its wifi and cart_net), which
# `http` takes the radio lease through; None: no radio to hold.
console = None

_FACES = {}
RELAYED = ()

# The pid holding the microphone, 0 for none: dev_mic keeps it, and the
# shell's recording indicator (runtime/wm/wm.py's overlay signature) reads it
# every frame without a call.
MIC = [0]
# 1 while a computer is signed in over SSH, and a moment after: net_item keeps
# it, and the shell's remote mark (runtime/wm/wm.py) reads it as it reads MIC.
REMOTE = [0]
# The pid whose stream the media service plays, 0 for none: dev_media keeps it.
MEDIA = [0]


def pid():
    return _L.current() if _L is not None else SHELL


def as_shell(fn):
    """`fn()` as the shell: a wake or a hold it makes is the shell's own."""
    if _L is None:
        return fn()
    was = _L.current()
    _L.current(SHELL)
    try:
        return fn()
    finally:
        _L.current(was)


def may(p, perm):
    g = grants
    if g is None or p == SHELL:
        return True
    have = g(p)
    return have is None or perm in have


def need(name):
    """The calling process's pid, or OSError(EPERM) without `name`'s
    permission."""
    p = pid()
    if not may(p, name):
        raise OSError(EPERM, 'needs "%s"' % name)
    return p


def _face(name):
    f = _FACES.get(name)
    if f is None:
        if name not in NAMES:
            return None
        try:
            f = __import__("dev_" + name)
        except ImportError:  # an image without the face
            return None
        _FACES[name] = f
        _moybyte.on_end("devices_first" if getattr(f, "SWEEP_FIRST", False)
                        else "devices", f.sweep)
    return f


def present(name):
    f = _face(name)
    return f is not None and f.present()


def api(name):
    f = _face(name)
    return f if f is not None and f.present() else None


def apis():
    return tuple(n for n in NAMES if n not in ("http", "socket") and (n in RELAYED or present(n)))


def error(e):
    """OSError with errno `e`, as both Pythons read it."""
    return OSError(e, "errno %d" % e)


def check(rc):
    """`rc` from a driver: itself when >= 0, else OSError(-rc)."""
    if rc < 0:
        raise error(-rc)
    return rc


def folder(cart):
    """`cart`'s folder as the C reads a path: absolute, the VM's working
    folder's where the cart's is relative; None for none. A run grant holds
    it (moy_app_grant_folder) as where its device handles reach the cart's
    own files."""
    path = cart.get("path") if cart else None
    if not path:
        return None
    path = str(path)
    if path[:1] != "/":
        import os
        here = os.getcwd()
        path = (here if here.endswith("/") else here + "/") + path
    return path
