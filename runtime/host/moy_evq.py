"""The service model's kernel half on CPython, by ctypes: the module `moy_evq`
as the boards and the desktop MicroPython import it, name for name
(native/moy_kernel/face.json has the list): the event queues (moy_evq.h),
the supervisor (moy_super.h) and the queue of calls into the VM (moy_vmq.h),
the C ones in the host's one library (runtime/host/host_native.py). The rows
here are the hand ones; the rest are runtime/host/moy_evq_face.py's,
generated."""

import ctypes
import json
import os

import face_ctypes
import native_build
from moy_evq_face import *  # noqa: F401,F403
from moy_evq_face import OK, RANGE
from moy_evq_face import (moy_evq_ev_t as _Ev, moy_notes_note_t as _moy_notes_note_t,
                          moy_status_item_t as _moy_status_item_t)

_KERNEL = os.path.join(native_build.ROOT, "native", "moy_kernel")

PART = native_build.Part("evq", ("moy_sync.h", "moy_evq.h", "moy_evq_codes.h", "moy_evq.c",
                                 "moy_super.h",
                                 "moy_super.c", "moy_vmq.h", "moy_vmq.c", "moy_screen_slot.h",
                                 "moy_screen_slot.c", "moy_status.h", "moy_status.c",
                                 "moy_notes.h", "moy_notes.c", "moy_items.h", "moy_items.c"),
                         (_KERNEL,))

SYSTEM = "system"
_VM = 0x01
_ALARMS = 0x02
_NOTIFY = 0x04
_APP = 48
_NAME = 24

_U32, _I, _P, _SZ, _B = ctypes.c_uint32, ctypes.c_int, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_bool
_VP = ctypes.c_void_p


_SIGS = (
    ("moy_screen_slot_frame", [_U32, _U32, _U32, _U32, ctypes.c_void_p, _I, _U32], _I),
    ("moy_screen_slot_pixels", [_U32, ctypes.POINTER(_I), ctypes.POINTER(_I),
                                ctypes.POINTER(_I)], ctypes.c_void_p),
    ("moy_evq_open", [_U32, _P, _P, _U32], _I),
    ("moy_evq_send", [_U32, _P, _P, _P, _SZ, ctypes.POINTER(_U32), ctypes.POINTER(_U32)], _I),
    ("moy_evq_take", [_U32, ctypes.POINTER(_Ev), _VP, _SZ], _I),
    ("moy_evq_kick", [_U32], None),
    ("moy_evq_reset", [], None),
    ("moy_super_charge", [_U32, _U32, _B], _I),
    ("moy_super_resume", [_U32], _B),
    ("moy_super_info", [_U32, ctypes.POINTER(_U32), ctypes.POINTER(_U32)], None),
    ("moy_super_reset", [], None),
    ("moy_vmq_next", [ctypes.POINTER(_U32), ctypes.POINTER(_U32), ctypes.POINTER(_P),
                      ctypes.POINTER(_VP), ctypes.POINTER(_SZ)], _I),
    ("moy_vmq_answer", [_U32, _P, _SZ], _I),
    ("moy_vmq_vm", [ctypes.c_bool], None),
    ("moy_evq_timer", [_U32, _U32, _U32, ctypes.POINTER(_U32)], _I),
    ("moy_evq_alarm", [_U32, _U32, _B, ctypes.POINTER(_U32)], _I),
    ("moy_status_gen", [], _U32),
    ("moy_status_get", [_I, ctypes.c_void_p], _B),
    ("moy_notes_take", [ctypes.c_void_p], _B),
    ("moy_notes_run", [], _U32),
    ("moy_evq_timers_run", [], _U32),
    ("moy_vmq_vm_up", [], ctypes.c_bool),
)


def _lib():
    return face_ctypes.lib(_SIGS)


def _b(s):
    return s.encode() if isinstance(s, str) else s


def open(pid, app, receives="", vm=False, alarms=False,  # noqa: A001 -- the module's name
         notify=False):
    return _lib().moy_evq_open(pid, _b(app), _b(receives) if receives else None,
                               (_VM if vm else 0) | (_ALARMS if alarms else 0)
                               | (_NOTIFY if notify else 0))


def send(frm, app, name, args):
    b = _b(args)
    took, denied = _U32(0), _U32(0)
    rc = _lib().moy_evq_send(frm, _b(app), _b(name), b, len(b), ctypes.byref(took),
                             ctypes.byref(denied))
    return (took.value if rc == 0 else -rc, denied.value)


def take(pid):
    ev = _Ev()
    buf = ctypes.create_string_buffer(256)
    rc = _lib().moy_evq_take(pid, ctypes.byref(ev), buf, len(buf))
    if rc == RANGE:
        buf = ctypes.create_string_buffer(ev.n + 1)
        rc = _lib().moy_evq_take(pid, ctypes.byref(ev), buf, len(buf))
    if rc != OK:
        return None
    return (ev.from_, ev.app.decode(), ev.name.decode(), _take_args(buf.raw[:ev.n]))


def quote(data, ascii):  # noqa: A002 -- the module's name
    """The bytes `data` as a JSON string (moy_json_quote_bytes)."""
    s = json.dumps("\udc00" + bytes(data).decode("ascii", "surrogateescape"), ensure_ascii=False)
    if ascii:
        return json.dumps(json.loads(s)).encode()
    return b'"\\udc00' + s[2:].encode("utf-8", "surrogateescape")


def blob(text, at):
    """The string of bytes whose quote is at `at` of the JSON `text`, and where it ends."""
    tail = text[at + 1:].decode("utf-8", "surrogateescape")
    s, end = json.decoder.scanstring(tail, 0)
    return (s[1:].encode("utf-8", "surrogateescape"),
            at + 1 + len(tail[:end].encode("utf-8", "surrogateescape")))


def _take_args(b):
    """A message's arguments: a str, or bytes where a string of bytes is in them."""
    return b if b'"\\udc00' in b else b.decode()


def screen_frame(pid, held, pressed, ms, max_ms, words=None):
    """moy_screen_slot_frame's mask; `words` an array('i') of input words."""
    if words is None:
        return _lib().moy_screen_slot_frame(int(pid), int(held), int(pressed), int(ms),
                                            None, 0, int(max_ms))
    return _lib().moy_screen_slot_frame(int(pid), int(held), int(pressed), int(ms),
                                        words.buffer_info()[0], len(words), int(max_ms))


def screen_pixels(pid):
    """The slot's bytes as a writable view, for its life, or None."""
    w, h, d = _I(), _I(), _I()
    addr = _lib().moy_screen_slot_pixels(int(pid), ctypes.byref(w), ctypes.byref(h),
                                         ctypes.byref(d))
    if not addr:
        return None
    n = w.value * h.value * d.value
    return memoryview((ctypes.c_uint8 * n).from_address(addr)).cast("B")


def charge(pid, cost_us, aborted):
    return _lib().moy_super_charge(pid, max(0, int(cost_us)) & 0xFFFFFFFF, bool(aborted))


def resume(pid):
    was = bool(_lib().moy_super_resume(pid))
    _lib().moy_evq_kick(pid)
    return was


def rungs(pid):
    o, s = _U32(0), _U32(0)
    _lib().moy_super_info(pid, ctypes.byref(o), ctypes.byref(s))
    return (o.value, s.value)


def vm(up=None):
    """The VM up or down for the queue (moy_vmq.h, WITH NO VM), set when `up`
    is given: whether it is up."""
    if up is not None:
        _lib().moy_vmq_vm(bool(up))
    return bool(_lib().moy_vmq_vm_up())


def timer(pid, ms, every=0):
    """A timer of `pid`'s queue (moy_evq.h, TIMERS): (rc, its id)."""
    t = _U32(0)
    rc = _lib().moy_evq_timer(pid, max(0, int(ms)), max(0, int(every)), ctypes.byref(t))
    return rc, t.value


def alarm(pid, ms, wakes=True):
    """An alarm of `pid`'s queue (moy_evq.h, TIMERS), naming its process to
    `woke` as it goes off where it `wakes`: (rc, its id)."""
    t = _U32(0)
    rc = _lib().moy_evq_alarm(pid, max(0, int(ms)), bool(wakes), ctypes.byref(t))
    return rc, t.value


def notes_take():
    n = _moy_notes_note_t()
    if not _lib().moy_notes_take(ctypes.byref(n)):
        return None
    return (n.id, n.pid, n.app.decode("utf-8", "replace"),
            n.summary.decode("utf-8", "replace"), n.body.decode("utf-8", "replace"),
            n.more.decode("utf-8", "replace"))


def notes_run():
    return min(_lib().moy_notes_run(), 0x3FFFFFFF)


def status_gen():
    return _lib().moy_status_gen() & 0x3FFFFFFF


def status_get(h):
    it = _moy_status_item_t()
    if not _lib().moy_status_get(int(h), ctypes.byref(it)) or not it.pid:
        return None
    return (it.pid, it.icon.decode(), it.state, it.order, it.age, it.shown, it.compiled)


def timers_run():
    """The due timers posted: the ms to the next one (0x3FFFFFFF: none)."""
    return min(_lib().moy_evq_timers_run(), 0x3FFFFFFF)


def next_call():
    t, pid, name, args, n = _U32(0), _U32(0), _P(), _VP(), _SZ(0)
    if _lib().moy_vmq_next(ctypes.byref(t), ctypes.byref(pid), ctypes.byref(name),
                           ctypes.byref(args), ctypes.byref(n)) != OK:
        return None
    text = ctypes.string_at(args, n.value).decode() if n.value else ""
    return (t.value, pid.value, name.value.decode(), text)


def answer(ticket, ans):
    b = _b(ans) if ans is not None else None
    return _lib().moy_vmq_answer(ticket, b, len(b) if b is not None else 0)


def reset():
    d = _lib()
    d.moy_evq_reset()
    d.moy_super_reset()
    d.moy_vmq_reset()
    d.moy_vmq_vm(True)
