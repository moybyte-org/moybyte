"""The `usb` device API's driver (native/moy_usb/moy_usb.h) on CPython, by
ctypes: the module `moy_usb` as the boards import it, name for name
(native/moy_usb/modmoy_usb.c has the list). The host has no USB host: the
C's stand-in answers for devices a test attaches (runtime/host/usb_sim.py)."""

from __future__ import annotations

import ctypes
import os

import host_native
import native_build
from ticks import _ticks_ms
from moy_usb_face import moy_usb_dev_t as _Dev

_USB = os.path.join(native_build.ROOT, "native", "moy_usb")
_INPUT = os.path.join(native_build.ROOT, "native", "moy_input")
_SPINE = os.path.join(native_build.ROOT, "native", "moy_spine")

PART = native_build.Part("usb", ("moy_usb.h", "moy_usb_phy.h", "moy_usb.c", "moy_usb_dev.c"), (_USB, _INPUT, _SPINE))

OTHER, HID, CDC, MIDI = 0, 1, 2, 3
KEYBOARD, MOUSE = 1, 2
EV_ATTACH, EV_DETACH, EV_REPORT, EV_DATA, EV_SENT = range(1, 6)

_U8, _U16, _U32, _I = ctypes.c_uint8, ctypes.c_uint16, ctypes.c_uint32, ctypes.c_int
_P = ctypes.c_void_p
_B = ctypes.c_char_p


_SIGS = (
    ("moy_usb_present", [], _I),
    ("moy_usb_open", [_U32], _I),
    ("moy_usb_close", [_U32], _I),
    ("moy_usb_sweep", [_U32], _U32),
    ("moy_usb_owner", [], _U32),
    ("moy_usb_count", [], _U32),
    ("moy_usb_bus", [], _U32),
    ("moy_usb_device", [_U32, ctypes.POINTER(_Dev)], _I),
    ("moy_usb_report", [_U32, _U8, _P, ctypes.c_size_t], _I),
    ("moy_usb_serial", [_U32, _U8, _U32], _I),
    ("moy_usb_write", [_U32, _U8, _B, ctypes.c_size_t], _I),
    ("moy_usb_read", [_U32, _U8, _P, ctypes.c_size_t], _I),
    ("moy_usb_source", [], _U32),
    ("moy_usb_sim", [_I], None),
    ("moy_usb_sim_attach", [_U8, _U8, _U8, _U16, _U16, _B], _I),
    ("moy_usb_sim_detach", [_U8], None),
    ("moy_usb_sim_in", [_U8, _B, ctypes.c_size_t], None),
    ("moy_usb_sim_out", [_U8, _P, ctypes.c_size_t, ctypes.POINTER(_U32)], _I),
    ("moy_usb_reset", [], None),
    ("moy_usb_console", [_I], _I),
    ("moy_usb_console_on", [], _I),
    ("moy_usb_dev_port", [], _I),
    ("moy_usb_sim_dev_port", [_I], None),
    ("moy_usb_vbus", [], _I),
    ("moy_usb_hidin_mice", [], _U32),
    ("moy_usb_hidin_stat", [_I], _U32),
    ("moy_usb_hidin_stats_clear", [], None),
    ("moy_usb_hidin_taken", [], None),
    ("moy_usb_hidin_source", [], _U32),
    ("moy_usb_hidin", [], _P),
    ("moy_usb_yield", [], _I),
    ("moy_usb_resume", [], None),
    ("moy_input_kernel", [], _P),
    ("moy_hidin_frame", [_P, _P, _U32], None),
    ("moy_hidin_take_mouse", [_P] + [ctypes.POINTER(ctypes.c_int32)] * 4
     + [ctypes.POINTER(_U8)], None),
    ("moy_hidin_pointer", [_P, ctypes.c_bool, _P, _U32, _P, _U32], None),
    ("moy_usb_sim_hid", [_U8, _U8, _U8, _B, ctypes.c_size_t], _U8),
    ("moy_usb_sim_hid_in", [_U8, _U8, _B, ctypes.c_size_t], None),
    ("moy_usb_pads", [], _U32),
    ("moy_usb_keyboards", [], _U32),
    ("moy_usb_pad", [_I, ctypes.POINTER(_U32)], _P),
    ("moy_usb_hid_map", [_I, ctypes.POINTER(_U8), ctypes.POINTER(_U8), _P, ctypes.c_size_t], _I),
    ("moy_usb_inject", [_U8, _U8, _B, ctypes.c_size_t, _U32], _I),
)

_LIB = [None]


def _lib():
    if _LIB[0] is None:
        path = host_native.build()
        if path is None:
            raise ImportError("moy_usb: no C compiler for the host build")
        d = ctypes.CDLL(path)
        for name, args, res in _SIGS:
            fn = getattr(d, name)
            fn.argtypes = args
            fn.restype = res
        _LIB[0] = d
    return _LIB[0]


def _wbuf(b):
    mv = memoryview(b).cast("B")
    return ctypes.cast((ctypes.c_char * len(mv)).from_buffer(mv), _P), len(mv)


def present():
    return bool(_lib().moy_usb_present())


def open(owner):  # noqa: A001 -- the board module's name
    return _lib().moy_usb_open(owner)


def close(owner):
    return _lib().moy_usb_close(owner)


def sweep(owner):
    return _lib().moy_usb_sweep(owner)


def owner():
    return _lib().moy_usb_owner()


def source():
    return _lib().moy_usb_source()


def count():
    return _lib().moy_usb_count()


def bus():
    return _lib().moy_usb_bus()


def console(on):
    return _lib().moy_usb_console(1 if on else 0)


def console_on():
    return bool(_lib().moy_usb_console_on())


def dev_port():
    return bool(_lib().moy_usb_dev_port())


def vbus():
    v = _lib().moy_usb_vbus()
    return None if v < 0 else bool(v)


def mice():
    return _lib().moy_usb_hidin_mice()


def pads():
    return _lib().moy_usb_pads()


def keyboards():
    return _lib().moy_usb_keyboards()


def hid_map(i):
    addr, iface, out = _U8(), _U8(), ctypes.create_string_buffer(512)
    n = _lib().moy_usb_hid_map(i, ctypes.byref(addr), ctypes.byref(iface), out, 512)
    return None if n < 0 else (addr.value, iface.value, out.raw[:min(n, 512)])


def inject(addr, iface, buf, hold_ms):
    b = bytes(buf)
    return _lib().moy_usb_inject(addr, iface, b, len(b), hold_ms)


def stats():
    return tuple(_lib().moy_usb_hidin_stat(i) for i in range(11))


def stats_clear():
    _lib().moy_usb_hidin_stats_clear()


def hidin_taken():
    """The kernel's frame took the input (the loop stage calls it in C)."""
    _lib().moy_usb_hidin_taken()


# -- the host's alone: what the kernel's frame does with the console's input
# on a board (native/moy_input/modmoy_input.c's loop stage) --

def hidin_source():
    return _lib().moy_usb_hidin_source()


def trace(level):
    """ESP-IDF's USB host log level: the host has none."""


def port_yield():
    """The drive's turn at the port (native/moy_usbdisk calls it in C)."""
    return _lib().moy_usb_yield()


def port_resume():
    _lib().moy_usb_resume()


def hidin_frame():
    """The console's USB keys since the last frame into its source."""
    lib = _lib()
    p = lib.moy_usb_hidin()
    if p:
        lib.moy_hidin_frame(p, lib.moy_input_kernel(), lib.moy_usb_hidin_source())


def pad_frame():
    """Each pad's buttons since the last frame into its source."""
    lib = _lib()
    src = _U32()
    for k in range(2):
        p = lib.moy_usb_pad(k, ctypes.byref(src))
        if p:
            lib.moy_hidin_frame(p, lib.moy_input_kernel(), src.value)


def hidin_mouse():
    """(dx, dy, wheel, pan, buttons) since the last take, or None while off."""
    lib = _lib()
    p = lib.moy_usb_hidin()
    if not p:
        return None
    v = [ctypes.c_int32() for _ in range(4)]
    b = _U8()
    lib.moy_hidin_take_mouse(p, *[ctypes.byref(x) for x in v], ctypes.byref(b))
    return tuple(x.value for x in v) + (b.value,)


def hidin_pointer(pointer):
    """The kernel frame's pointer step over the USB mice: their frame on the
    console's source and `pointer` (moy_hidin_pointer)."""
    lib = _lib()
    p = lib.moy_usb_hidin()
    if p:
        lib.moy_hidin_pointer(p, lib.moy_usb_hidin_mice() > 0, lib.moy_input_kernel(),
                              lib.moy_usb_hidin_source(), ctypes.byref(pointer),
                              _ticks_ms() & ((1 << 30) - 1))


def device(i):
    d = _Dev()
    if _lib().moy_usb_device(i, ctypes.byref(d)) != 0:
        return None
    return (d.addr, d.cls, d.kind, d.iface_class, d.vid, d.pid, d.name.decode())


def report(owner, addr, buf):
    p, n = _wbuf(buf)
    return _lib().moy_usb_report(owner, addr, p, n)


def serial(owner, addr, baud):
    return _lib().moy_usb_serial(owner, addr, baud)


def write(owner, addr, buf):
    b = bytes(buf)
    return _lib().moy_usb_write(owner, addr, b, len(b))


def read(owner, addr, buf):
    p, n = _wbuf(buf)
    return _lib().moy_usb_read(owner, addr, p, n)


def sim(on):
    _lib().moy_usb_sim(1 if on else 0)


def sim_dev_port(on):
    _lib().moy_usb_sim_dev_port(1 if on else 0)


def sim_attach(addr, cls, kind, vid, pid, name):
    return _lib().moy_usb_sim_attach(addr, cls, kind, vid, pid, name.encode())


def sim_detach(addr):
    _lib().moy_usb_sim_detach(addr)


def sim_in(addr, buf):
    b = bytes(buf)
    _lib().moy_usb_sim_in(addr, b, len(b))


def sim_hid(addr, iface, kind, map_):
    b = bytes(map_)
    return _lib().moy_usb_sim_hid(addr, iface, kind, b, len(b))


def sim_hid_in(addr, iface, buf):
    b = bytes(buf)
    _lib().moy_usb_sim_hid_in(addr, iface, b, len(b))


def sim_out(addr):
    buf = bytearray(512)
    baud = _U32()
    p, n = _wbuf(buf)
    k = _lib().moy_usb_sim_out(addr, p, n, ctypes.byref(baud))
    return None if k < 0 else (bytes(buf[:k]), baud.value)


def reset():
    _lib().moy_usb_reset()
