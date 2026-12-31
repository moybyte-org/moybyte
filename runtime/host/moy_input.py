# Map (grep -n a name to jump there):
#   Pointer                      the screen-space cursor (_moy_input_ptr_t)
#   InputSource                  one producer's held set, key and pointer sample
#   InputTable                   the merged table every surface reads
#   HostInputTable               the same table over the host's eight names
#   pointer_state                the pointer a cart sees
#   kernel                       the drivers' table; keyboard/touch/trackball/kick
#   Bus                          a machine.I2C-shaped fake as the drivers' C bus
#   KbdDriver                    the T-Deck keyboard's C driver over a Bus
#   TouchDriver                  a touch controller's C driver over a Bus
#   FaceDriver                   the Faces Gamepad3's and Keyboard3's C driver over a Bus
#   HeldPoint                    the no-news contract on its own
#   map_point                    a raw point onto the glass
#   HidMachine                   the BLE keyboard central's machine over a fake stack
#   event                        a key event: its code and modifiers
#   InputTable.reader            the event rings' readers (moy_event.h): events, pending
#   RingSource                   a source that is its ring alone: a lease's, a device API's
"""The input table (native/moy_input) on CPython, by ctypes: the module
`moy_input` as the boards and the browser import it, name for name
(docs/history/kernel_survival_2026-10.md section 4.1). A VM's `import moy_input` is the
native module (native/moy_input/modmoy_input.c), which always wins over this
file; CPython has no such module, so this is what it finds. The names are
those native/moy_input/face.json lists: the rows here are the hand ones, the
rest are runtime/host/moy_input_face.py's, generated.

  NAMES            the buttons, in libmoy's moy_button order with the console's
                   own names after it; HOST_NAMES is the host's prefix of it
  InputTable       the merged input every surface reads, and the masks: all
                   eighteen names. HostInputTable is the same table over
                   HOST_NAMES, the eight the simulator's keyboard and mouse
                   can press (the browser's and the simulator's are
                   InputTable: a gamepad held at either presses all
                   eighteen); a name outside a table's names is refused
  InputSource      one producer's held set and key, a row of kind SRC
  Pointer          a screen-space cursor: trackball-relative, touch-absolute
  pointer_state    the pointer a CART sees, one answer for every tier

Every producer writes its own source and only that; begin_frame() is the
union's one author, so read held()/pressed()/button_masks() after it, the way
the frame loop does (poll every source, then begin_frame, then handle_input).
`release_all` on a source means "I hold nothing"; on the table it means
"everybody let go". moy_input.h has the rest of the contract.
"""

from __future__ import annotations

import ctypes
import os

import host_native
import native_build
from moy_input_face import *  # noqa: F401,F403
from moy_input_face import (
    SOURCES, UNION, CONTACTS, SLOT_WORDS, CURSOR_IDLE_MS, P_NONE, P_LIVE, P_HELD, P_CLICK, MODS_AT, EV_FIELDS,
    EV_T, EV_SRC, EV_KIND, EV_PROV, EV_A, EV_ID, EV_B, EV_ALL, PROV_ISR, EV_DEPTH)
from ticks import _ticks_ms, _ticks_us
from moy_input_face import (
    moy_event_t as _Event, moy_hid_addr_t as _Addr, moy_hid_ops_t as _HidOps,
    moy_hid_peer_t as _Peer,
    moy_input_ptr_t as _moy_input_ptr_t,
    moy_i2c_t as _Ops, moy_input_isr_t as _Isr, moy_input_ring_info_t as _Ring,
    moy_kbd_t as _Kbd, moy_face_t as _Face, moy_touch_held_t as _Held, moy_touch_map_t as _Map,
    moy_touch_pt_t as _Pt, moy_touchdev_t as _Touch, moy_input_contact_t as _Contact,
    moy_touch_palm_t as _Palm)

_INPUT = os.path.join(native_build.ROOT, "native", "moy_input")
_SPINE = os.path.join(native_build.ROOT, "native", "moy_spine")
_SHIM = os.path.join(_INPUT, "moy_input.c")

# libmoy's moy_button enum (lua_ext.MOY_BUTTONS, pinned against the vendored
# header by tests/test_moy_button_order.py), then the console's own buttons.
NAMES = ("left", "right", "up", "down", "a", "b", "run", "home",
         "x", "y", "stop", "save", "share", "select", "start", "full", "l", "r")
HOST_NAMES = NAMES[:8]
_BIT = {n: i for i, n in enumerate(NAMES)}

_TICKS_MASK = (1 << 30) - 1     # the VM's ticks_ms period
_TICKS_US_MASK = (1 << 30) - 1  # and its ticks_us period: an event's stamp
OK, STALE, FULL, NOMEM, BAD = range(5)

_U8 = ctypes.c_uint8
_U32 = ctypes.c_uint32
_I32 = ctypes.c_int32
_I = ctypes.c_int
_P = ctypes.c_void_p
_B = ctypes.c_bool
_PU32 = ctypes.POINTER(_U32)


class Pointer(_moy_input_ptr_t):
    """A screen-space cursor (_moy_input_ptr_t). The trackball drives it
    relatively and shows it; touch places it absolutely and keeps it hidden;
    it auto-hides after `idle_ms` without trackball movement. `hovers` is set
    by a source that reports a position with nothing held (a mouse): such a
    pointer never expires, a touched one lingers POINTER_LINGER_MS, and one nothing has touched is dead. `fresh` says
    this frame's sample came from the hardware rather than a repeat."""

    def __init__(self, w, h, idle_ms=CURSOR_IDLE_MS):
        super().__init__()
        _lib().moy_input_ptr_init(ctypes.byref(self), w, h, idle_ms, _now())

    def move(self, dx, dy):
        _lib().moy_input_ptr_move(ctypes.byref(self), int(dx), int(dy), _now())

    def place(self, x, y):
        _lib().moy_input_ptr_place(ctypes.byref(self), int(x), int(y), _now())

    def live(self):
        """Held, hovered, or moved or placed less than POINTER_LINGER_MS ago."""
        return _lib().moy_input_ptr_live(ctypes.byref(self), _now())

    def tick(self, now):
        _lib().moy_input_ptr_tick(ctypes.byref(self), now & _TICKS_MASK)


_SIGS = (
    ("moy_input_new", [_U8], _P),
    ("moy_input_kernel", [], _P),
    ("moy_input_vm_stop", [], None),
    ("moy_input_free", [_P], None),
    ("moy_input_source", [_P, ctypes.c_char_p, _U8, _PU32], _I),
    ("moy_input_source_player", [_P, _U32, ctypes.POINTER(_U8)], _I),
    ("moy_input_set_player", [_P, _U32, _U8], _I),
    ("moy_input_set_held", [_P, _U32, _U8, _B], _I),
    ("moy_input_set_mask", [_P, _U32, _U32], _I),
    ("moy_input_release", [_P, _U32], _I),
    ("moy_input_set_key", [_P, _U32, _I32], _I),
    ("moy_input_key", [_P, _U32, _I32], _I),
    ("moy_input_source_key", [_P, _U32, ctypes.POINTER(_I32)], _I),
    ("moy_input_source_held", [_P, _U32], _U32),
    ("moy_input_begin_frame", [_P, _U32], None),
    ("moy_input_set_repeat", [_P, _I32, _I32], None),
    ("moy_input_get_repeat", [_P, ctypes.POINTER(_I32), ctypes.POINTER(_I32)], None),
    ("moy_input_add_steps", [_P, _U8, _U32], _I),
    ("moy_input_add_key_repeats", [_P, _I32, _U32], _I),
    ("moy_input_add_wheel", [_P, _I32, _I32], None),
    ("moy_input_set_own_repeat", [_P, _U32, _B], _I),
    ("moy_input_own_repeat", [_P, _U32], _B),
    ("moy_input_repeats", [_P, _U8], _U32),
    ("moy_input_rep_word", [_P], _U32),
    ("moy_input_key_repeats", [_P, ctypes.POINTER(_I32)], _U32),
    ("moy_input_ball_coast", [ctypes.POINTER(_I32)], _I32),
    ("moy_input_set_typing", [_P, _U32, _I32], _I),
    ("moy_input_source_typing", [_P, _U32], _I32),
    ("moy_input_release_all", [_P], None),
    ("moy_input_spend_edges", [_P], None),
    ("moy_input_spend_key", [_P], None),
    ("moy_input_clear_edges", [_P], None),
    ("moy_input_keep_edges", [_P], None),
    ("moy_input_tick_edges", [_P], None),
    ("moy_input_drop_edges", [_P], None),
    ("moy_input_masks", [_P, _U8, _PU32, _PU32], None),
    ("moy_input_released", [_P], _U32),
    ("moy_input_kept", [_P], _U32),
    ("moy_input_news", [_P, _PU32], _I),
    ("moy_input_source_name", [_P, _U32, ctypes.c_char_p, ctypes.c_size_t], _I),
    ("moy_input_last_key", [_P], _I32),
    ("moy_input_key_event", [_P], _I32),
    ("moy_input_key_press", [_P], _I32),
    ("moy_input_set_last_key", [_P, _I32], None),
    ("moy_input_typed", [_I32], _I32),
    ("moy_input_set_mods", [_P, _U32, _U8], _I),
    ("moy_input_source_mods", [_P, _U32], _U8),
    ("moy_input_mods", [_P], _U8),
    ("moy_input_cart_keys", [_P], _B),
    ("moy_input_scroll", [_P, _U32, _I32, _I32], _I),
    ("moy_input_set_pointer_buttons", [_P, _U32, _U8], _I),
    ("moy_input_source_pointer_buttons", [_P, _U32], _U8),
    ("moy_input_wheel", [_P, ctypes.POINTER(_I32), ctypes.POINTER(_I32)], None),
    ("moy_input_pointer_buttons", [_P, ctypes.POINTER(_U8)], _U8),
    ("moy_input_set_cart_keys", [_P, _B], None),
    ("moy_input_players", [_P, ctypes.POINTER(_U8)], _U8),
    ("moy_input_multi", [_P], _B),
    ("moy_input_text_mode", [_P], _B),
    ("moy_input_set_text_mode", [_P, _B], None),
    ("moy_input_ptr_init", [_P, _I32, _I32, _I32, _U32], None),
    ("moy_input_ptr_move", [_P, _I32, _I32, _U32], None),
    ("moy_input_ptr_place", [_P, _I32, _I32, _U32], None),
    ("moy_input_ptr_live", [_P, _U32], _B),
    ("moy_input_ptr_tick", [_P, _U32], None),
    ("moy_input_point", [_P, _U32, _I32, _I32, _B, _B, _B], _I),
    ("moy_input_point_cancel", [_P, _U32], _I),
    ("moy_input_ptr_apply", [_P, _P, _U32], _I),
    ("moy_input_contacts", [_P, _U32, ctypes.POINTER(_Contact), _U8], _I),
    ("moy_input_ptr_contacts", [_P, _P, ctypes.POINTER(_Contact), _U8], _U8),
)


_EV_SIGS = (
    ("moy_input_ring_open", [_P, ctypes.c_char_p, _U8, _U32, _PU32], _I),
    ("moy_input_radio", [_P, _U8, ctypes.c_bool, _U32, ctypes.POINTER(ctypes.c_bool)], _I),
    ("moy_input_radio_source", [_P, _PU32], _I),
    ("moy_input_radio_up", [_P, _U8], ctypes.c_bool),
    ("moy_input_ring_close", [_P, _U32], _I),
    ("moy_input_isr_attach", [_P, _U32, ctypes.POINTER(_Isr)], _I),
    ("moy_input_isr_detach", [ctypes.POINTER(_Isr)], None),
    ("moy_input_isr_put", [ctypes.POINTER(_Isr), _U8, ctypes.c_uint16, ctypes.c_uint16, _U32],
     None),
    ("moy_input_src_name", [_P, ctypes.c_uint16, ctypes.c_char_p, ctypes.c_size_t], _I),
    ("moy_input_source_events", [_P, _U32, _U8, _U32], _I),
    ("moy_input_post", [_P, _U32, _U8, ctypes.c_uint16, ctypes.c_uint16, _U32], _I),
    ("moy_input_ring_info", [_P, _U32, ctypes.POINTER(_Ring)], _I),
    ("moy_input_reader", [_P, _U32, ctypes.POINTER(_I)], _I),
    ("moy_input_reader_free", [_P, _I], _I),
    ("moy_input_reader_only", [_P, _I, _U32], _I),
    ("moy_input_events", [_P, _I, ctypes.POINTER(_Event), ctypes.c_size_t], ctypes.c_size_t),
    ("moy_input_pending", [_P, _I], ctypes.c_size_t),
    ("moy_input_now_us", [], _U32),
)

_LIB = [None]


# This module's share of the host's one library (runtime/host/host_native.py).
PART = native_build.Part("input", ("moy_input.h", "moy_event.h", "moy_htab.h", "moy_touch.h", "moy_drivers.h",
                                   "moy_hid.h", "moy_hidrep.h", "moy_touch.c", "moy_kbd.c", "moy_touchdev.c",
                                   "moy_face.c", "moy_pad3.c", "moy_kb3.c", "moy_hid.c", "moy_hidrep.c", "moy_tpad.h", "moy_tpad.c"),
                         (_INPUT, _SPINE), shim=_SHIM)


def build(verbose=False):
    return host_native.build(verbose)


def _lib():
    if _LIB[0] is None:
        path = build()
        if path is None:
            raise ImportError("moy_input: no C compiler for the host build")
        d = ctypes.CDLL(path)
        for name, args, res in _SIGS + _DRV_SIGS + _EV_SIGS:
            fn = getattr(d, name)
            fn.argtypes = args
            fn.restype = res
        _LIB[0] = d
    return _LIB[0]


def _now():
    return _ticks_ms() & _TICKS_MASK


def _check(rc, what="input"):
    if rc == OK:
        return
    if rc == STALE:
        raise ValueError("stale %s handle" % what)
    if rc == FULL:
        raise OSError(28, "the input table's sources are full")
    if rc == BAD:
        raise ValueError("%s: refused" % what)
    raise MemoryError


class InputSource:
    """One producer's half of the input: its own held set and its own key.

    `release_all` here means "I hold nothing", which is NOT the table's
    "everybody let go": a driver clears ITS source; a modal that wants every
    button dropped calls the table's release_all()."""

    def __init__(self, state, name, h):
        self.state = state
        self.name = name
        self.h = h

    @property
    def player(self):
        p = _U8()
        _check(_lib().moy_input_source_player(self.state._t, self.h, ctypes.byref(p)))
        return p.value

    @player.setter
    def player(self, value):
        _check(_lib().moy_input_set_player(self.state._t, self.h, value), "player")

    def release_all(self):
        _lib().moy_input_release(self.state._t, self.h)

    def set_button(self, name, held):
        i = self.state._index(name)
        _lib().moy_input_set_held(self.state._t, self.h, i, bool(held))

    set_held = set_button

    def held_names(self):
        bits = _lib().moy_input_source_held(self.state._t, self.h)
        return {n for i, n in enumerate(NAMES) if bits & (1 << i)}

    @property
    def last_key(self):
        k = _I32()
        _lib().moy_input_source_key(self.state._t, self.h, ctypes.byref(k))
        return k.value

    @last_key.setter
    def last_key(self, value):
        """A source that did not type must not zero another source's key:
        ownership moves on a NEW nonzero value, and only the owner going quiet
        hands the slot to whoever else is still typing."""
        _lib().moy_input_set_key(self.state._t, self.h, value or 0)

    @property
    def mods(self):
        return _lib().moy_input_source_mods(self.state._t, self.h)

    @mods.setter
    def mods(self, value):
        """The modifiers this source holds now (CTRL | SHIFT | ALT | SUPER)."""
        _check(_lib().moy_input_set_mods(self.state._t, self.h, int(value) & 0xFF), "mods")

    @property
    def typing(self):
        return _lib().moy_input_source_typing(self.state._t, self.h)

    @typing.setter
    def typing(self, value):
        """The key this source holds down for typing (a key event, 0 none):
        the table repeats it into `key_repeats`, and no cart reads it."""
        _check(_lib().moy_input_set_typing(self.state._t, self.h, int(value or 0)), "typing")

    @property
    def own_repeat(self):
        return bool(_lib().moy_input_own_repeat(self.state._t, self.h))

    @own_repeat.setter
    def own_repeat(self, value):
        """This source's device repeats its own held keys (a browser's
        keyboard): the merge owes its buttons and its typing level no
        repeats, and its producer adds the device's (`add_steps`,
        `add_key_repeats`)."""
        _check(_lib().moy_input_set_own_repeat(self.state._t, self.h, bool(value)),
               "own_repeat")

    @property
    def pointer_buttons(self):
        return _lib().moy_input_source_pointer_buttons(self.state._t, self.h)

    @pointer_buttons.setter
    def pointer_buttons(self, held):
        """The pointer buttons this source holds now (PB_*)."""
        _check(_lib().moy_input_set_pointer_buttons(self.state._t, self.h, int(held) & 0xFF),
               "pointer_buttons")

    def scroll(self, dx, dy):
        """Wheel notches, across and down, added to this frame's."""
        _check(_lib().moy_input_scroll(self.state._t, self.h, int(dx), int(dy)), "scroll")

    def point(self, x, y, down, edge=False, fresh=True):
        """This source's pointer sample, standing until it writes another."""
        _check(_lib().moy_input_point(self.state._t, self.h, int(x), int(y), bool(down),
                                      bool(edge), bool(fresh)), "point")

    def point_cancel(self):
        """This source's pointer, up, let go by a cancel: the frame's lift
        taps nothing (the pointer's `cancel`)."""
        _check(_lib().moy_input_point_cancel(self.state._t, self.h), "point_cancel")

    def contacts(self, seq):
        """This source's contact set, each item (x, y, id, flags) in glass
        coordinates, ids from contact_id()."""
        n = min(len(seq), CONTACTS)
        buf = (_Contact * CONTACTS)()
        for i in range(n):
            x, y, cid, flags = seq[i]
            buf[i].x, buf[i].y, buf[i].id, buf[i].flags = int(x), int(y), int(cid), int(flags)
        _check(_lib().moy_input_contacts(self.state._t, self.h, buf, n), "contacts")

    def key(self, value):
        """A one-shot key: delivered as this source's key for exactly one frame."""
        _check(_lib().moy_input_key(self.state._t, self.h, value), "key")

    def set_events(self, prov, depth):
        """This source's event ring made again, empty: `prov` (PROV_*) and
        `depth` records."""
        _check(_lib().moy_input_source_events(self.state._t, self.h, prov, depth), "events")

    def post(self, kind, a=0, id=0, b=0):
        """A record of the producer's own, stamped now."""
        _check(_lib().moy_input_post(self.state._t, self.h, kind, a & 0xFFFF, id & 0xFFFF,
                                     b & 0xFFFFFFFF), "post")

    def ring(self):
        """(depth, count, drops, prov, internal, src): this source's ring."""
        g = _Ring()
        _check(_lib().moy_input_ring_info(self.state._t, self.h, ctypes.byref(g)), "ring")
        return (g.depth, g.count, g.drops, g.prov, g.internal, g.src)


class RingSource:
    """A source that is its ring alone (moy_input.h's ring sources). An ISR
    source's post() is its ISR writer's put (moy_input_isr_put), which counts
    its drops as readers find them."""

    def __init__(self, table, h, prov):
        self.table = table
        self.h = h
        self._isr = None
        if prov == PROV_ISR:
            self._isr = _Isr()
            _check(_lib().moy_input_isr_attach(table._t, h, ctypes.byref(self._isr)), "isr")

    def post(self, kind, a=0, id=0, b=0):
        if self._isr is not None:
            _lib().moy_input_isr_put(ctypes.byref(self._isr), kind, a & 0xFFFF, id & 0xFFFF,
                                     b & 0xFFFFFFFF)
            return
        _check(_lib().moy_input_post(self.table._t, self.h, kind, a & 0xFFFF, id & 0xFFFF,
                                     b & 0xFFFFFFFF), "post")

    def ring(self):
        """(depth, count, drops, prov, internal, src): this source's ring."""
        g = _Ring()
        _check(_lib().moy_input_ring_info(self.table._t, self.h, ctypes.byref(g)), "ring")
        return (g.depth, g.count, g.drops, g.prov, g.internal, g.src)

    def close(self):
        if self._isr is not None:
            _lib().moy_input_isr_detach(ctypes.byref(self._isr))
        _check(_lib().moy_input_ring_close(self.table._t, self.h), "close")


class InputTable:
    """The merged input every surface reads: the union of the sources, its
    edges, the per-player views and the masks. player=None is the shell's view
    (every source); player=n is a cart's btn(name, n)."""

    BUTTONS = NAMES

    def __init__(self, _table=None):
        self.pointer = None         # the screen-space Pointer, once wired
        self.fingers = None         # two fingers' reading, while down (two_fingers.py)
        n = len(self.BUTTONS)
        assert self.BUTTONS == NAMES[:n]
        self._n = n
        self._kept = _table is not None     # the kernel's: never freed
        self._t = _table if _table is not None else _lib().moy_input_new(n)
        if not self._t:
            raise MemoryError("moy_input: no table")
        self._srcs = {}
        self._m = (_U32(), _U32())
        self._w = (_I32(), _I32())
        self._default = self.source("local")

    def __del__(self):
        t = getattr(self, "_t", None)
        if t and _LIB[0] is not None and not self._kept:
            _LIB[0].moy_input_free(t)
            self._t = None

    def _index(self, name):
        i = _BIT.get(name)
        if i is None or i >= self._n:
            raise ValueError("unknown button: " + str(name))
        return i

    # -- sources -------------------------------------------------------------
    def source(self, name, player=0):
        """The named source a producer writes through. Idempotent: the same
        name always returns the same object, so a driver may re-resolve it."""
        s = self._srcs.get(name)
        if s is None:
            h = _U32()
            _check(_lib().moy_input_source(self._t, name.encode(), player, ctypes.byref(h)),
                   "source")
            s = InputSource(self, name, h.value)
            self._srcs[name] = s
        return s

    # -- the frame -------------------------------------------------------------
    def begin_frame(self, now=0):
        """The merge, on the caller's clock in ms (0: none, so nothing
        repeats)."""
        _lib().moy_input_begin_frame(self._t, int(now) & _TICKS_MASK)

    def set_repeat(self, delay_ms, rate_ms):
        _lib().moy_input_set_repeat(self._t, int(delay_ms), int(rate_ms))

    @property
    def repeat(self):
        """(delay, period) of a held button's repeat, in ms."""
        d, r = _I32(), _I32()
        _lib().moy_input_get_repeat(self._t, ctypes.byref(d), ctypes.byref(r))
        return d.value, r.value

    def repeats(self, name):
        """This frame's repeats of button `name`, and the steps added to it
        (a count, never an edge: btnp and pressed() do not see it)."""
        b = _BIT.get(name)
        return 0 if b is None else _lib().moy_input_repeats(self._t, b)

    def steps(self, name):
        """The steps `name` makes this frame: its press edge and its repeats."""
        return int(self.pressed(name)) + self.repeats(name)

    def add_steps(self, name, n):
        """A producer's `n` steps on `name` this frame (the trackball's)."""
        if n > 0:
            _check(_lib().moy_input_add_steps(self._t, self._index(name), int(n)), "add_steps")

    def add_key_repeats(self, ev, n):
        """A producer's `n` repeats of key event `ev` this frame (an
        own_repeat source's): a chord and a key that types no byte add none."""
        if n > 0:
            _check(_lib().moy_input_add_key_repeats(self._t, int(ev), int(n)),
                   "add_key_repeats")

    def add_wheel(self, dx, dy):
        """Wheel notches added to this frame's, after the merge: the shell's
        own (two fingers that move together, runtime/shell/two_fingers.py)."""
        _lib().moy_input_add_wheel(self._t, int(dx), int(dy))

    @property
    def rep_word(self):
        """The four directions' repeats, a byte each: left, right, up, down."""
        return _lib().moy_input_rep_word(self._t)

    @property
    def key_repeats(self):
        """This frame's repeats of the key held for typing."""
        return _lib().moy_input_key_repeats(self._t, None)

    @property
    def repeat_key(self):
        """The byte those repeats type."""
        ev = _I32()
        _lib().moy_input_key_repeats(self._t, ctypes.byref(ev))
        return _lib().moy_input_typed(ev.value)

    def keep_edges(self):
        _lib().moy_input_keep_edges(self._t)

    def tick_edges(self):
        _lib().moy_input_tick_edges(self._t)

    def drop_edges(self):
        _lib().moy_input_drop_edges(self._t)

    def spend_edges(self):
        """A surface took this frame's edges and steps, `typed` with them:
        none after it sees them, and a held button keeps repeating on its
        schedule."""
        _lib().moy_input_spend_edges(self._t)

    def spend_key(self):
        """A surface took the keyboard: this frame's `typed` is spent, and
        the byte held now is not a press until it is let go and pressed
        again."""
        _lib().moy_input_spend_key(self._t)

    def clear_edges(self):
        """`spend_edges`, and every held repeat's delay starts over: the tap
        that opened a modal must not also act inside it."""
        _lib().moy_input_clear_edges(self._t)

    def release_all(self):
        """EVERYBODY let go: every source, and the merged set. A driver saying
        "I hold nothing" wants source.release_all()."""
        _lib().moy_input_release_all(self._t)

    def set_button(self, name, held):
        """Writes the table's own source, "local"."""
        self._default.set_button(name, held)

    set_held = set_button

    @property
    def last_key(self):
        return _lib().moy_input_last_key(self._t)

    @last_key.setter
    def last_key(self, value):
        _lib().moy_input_set_last_key(self._t, value or 0)

    @property
    def typed(self):
        """The byte `last_key` types where it is a fresh press this frame,
        else 0: the one typed-key edge every surface reads (THE PRESS,
        native/moy_input/moy_input.h)."""
        return _lib().moy_input_key_press(self._t)

    @property
    def key_event(self):
        """The frame's key event: its code and the modifiers held with it.
        `last_key` is the byte it types."""
        return _lib().moy_input_key_event(self._t)

    @key_event.setter
    def key_event(self, value):
        _lib().moy_input_set_last_key(self._t, value or 0)

    @property
    def mods(self):
        """The key event's modifiers and every source's held ones."""
        return _lib().moy_input_mods(self._t)

    @property
    def wheel_x(self):
        """The frame's wheel notches across (positive right), every source's."""
        _lib().moy_input_wheel(self._t, ctypes.byref(self._w[0]), ctypes.byref(self._w[1]))
        return self._w[0].value

    @property
    def wheel_y(self):
        """The frame's wheel notches down (positive down), every source's."""
        _lib().moy_input_wheel(self._t, ctypes.byref(self._w[0]), ctypes.byref(self._w[1]))
        return self._w[1].value

    @property
    def pointer_buttons(self):
        """The pointer's buttons held this frame (PB_*), every source's."""
        return _lib().moy_input_pointer_buttons(self._t, None)

    @property
    def pointer_pressed(self):
        """The pointer's buttons that went down this frame."""
        p = _U8()
        _lib().moy_input_pointer_buttons(self._t, ctypes.byref(p))
        return p.value

    @property
    def cart_keys(self):
        """A game owns the keyboard: a desk keyboard's letters are its buttons too."""
        return _lib().moy_input_cart_keys(self._t)

    @cart_keys.setter
    def cart_keys(self, on):
        _lib().moy_input_set_cart_keys(self._t, bool(on))

    @property
    def text_mode(self):
        return _lib().moy_input_text_mode(self._t)

    @text_mode.setter
    def text_mode(self, on):
        _lib().moy_input_set_text_mode(self._t, bool(on))

    # -- the reads -------------------------------------------------------------
    def _masks(self, player):
        h, p = self._m
        _lib().moy_input_masks(self._t, UNION if player is None else player,
                               ctypes.byref(h), ctypes.byref(p))
        return h.value, p.value

    def button_masks(self, order, player=None, out=None):
        """(held, pressed) as bitmasks over `order`, in ONE call. `order` is
        the protocol's (callers pass lua_ext.MOY_BUTTONS): a mask packed in the
        wrong order gave every Lua cart a d-pad rotated a quarter turn, with no
        crash, no test and no frame hash. `player` is the caller's for the same
        reason; None is the union. `out`, a caller-owned two-slot list, is
        filled and returned instead of a new tuple."""
        h, p = self._masks(player)
        n = len(order)
        if tuple(order) == NAMES[:n]:
            m = (1 << n) - 1
            h &= m
            p &= m
        else:
            hh = pp = 0
            for i, name in enumerate(order):
                b = _BIT.get(name)
                if b is not None:
                    if h & (1 << b):
                        hh |= 1 << i
                    if p & (1 << b):
                        pp |= 1 << i
            h, p = hh, pp
        if out is None:
            return h, p
        out[0] = h
        out[1] = p
        return out

    def held(self, name, player=None):
        b = _BIT.get(name)
        return b is not None and bool(self._masks(player)[0] & (1 << b))

    def pressed(self, name, player=None):
        b = _BIT.get(name)
        return b is not None and bool(self._masks(player)[1] & (1 << b))

    def released(self, name):
        b = _BIT.get(name)
        return b is not None and bool(_lib().moy_input_released(self._t) & (1 << b))

    def any_held(self):
        """Is any button held this frame, by any source?"""
        return bool(self._masks(None)[0])

    def any_pressed(self):
        """Did any button go down this frame, by any source?"""
        return bool(self._masks(None)[1])

    def held_names(self):
        h = self._masks(None)[0]
        return {n for i, n in enumerate(NAMES) if h & (1 << i)}

    def kept_names(self):
        """The press edges kept for a paced cart's next tick."""
        k = _lib().moy_input_kept(self._t)
        return {n for i, n in enumerate(NAMES) if k & (1 << i)}

    def news(self):
        """The name of the source that brought news -- a button going down, a
        new key, a press of its pointer -- since the last ask, or None."""
        h = _U32()
        if not _lib().moy_input_news(self._t, ctypes.byref(h)):
            return None
        buf = ctypes.create_string_buffer(32)
        if _lib().moy_input_source_name(self._t, h.value, buf, 32) != OK:
            return None
        return buf.value.decode()

    def source_players(self):
        """The distinct player slots the sources sit on (at least one)."""
        out = (_U8 * SOURCES)()
        n = _lib().moy_input_players(self._t, out)
        return tuple(out[i] for i in range(n))

    def apply_pointer(self, pointer):
        """The frame's pointer sample into `pointer`: P_HELD while down, with
        P_CLICK on its press edge; 0 when no source has a sample."""
        return _lib().moy_input_ptr_apply(self._t, ctypes.byref(pointer), _now())

    _cbuf = None

    def contacts(self, pointer, buf):
        """The frame's contacts in `pointer`'s surface, each written into
        buf[i], a list of four the caller keeps: x, y, id, flags (C_EDGE,
        C_PRIMARY). Returns how many."""
        c = self._cbuf
        if c is None:
            c = self._cbuf = (_Contact * CONTACTS)()
        n = _lib().moy_input_ptr_contacts(self._t, ctypes.byref(pointer), c,
                                          min(len(buf), CONTACTS))
        for i in range(n):
            row = buf[i]
            k = c[i]
            row[0] = k.x
            row[1] = k.y
            row[2] = k.id
            row[3] = k.flags
        return n

    def multi(self):
        """Do the sources sit on more than one player slot?"""
        return _lib().moy_input_multi(self._t)

    # -- the event rings -----------------------------------------------------
    def reader(self, kinds=EV_ALL, only=0):
        """A reader of `kinds` (a mask of 1 << kind): its number. `only`, a
        ring source's handle, is the one source it reads."""
        r = _I()
        _check(_lib().moy_input_reader(self._t, kinds, ctypes.byref(r)), "reader")
        if only:
            rc = _lib().moy_input_reader_only(self._t, r.value, only)
            if rc != OK:
                _lib().moy_input_reader_free(self._t, r.value)
                _check(rc, "reader")
        return r.value

    def reader_free(self, r):
        _check(_lib().moy_input_reader_free(self._t, r), "reader")

    def events(self, into, r):
        """Reader `r`'s records into `into` (an array('i'), EV_FIELDS ints a
        record, as many as fit), each stamp on the microsecond clock wrapping
        at 2^30, time.ticks_us's on a board; answers how many."""
        cap = len(into) // EV_FIELDS
        if cap == 0:
            return 0
        buf = (_Event * cap)()
        clock = _lib().moy_input_now_us()
        ticks = _ticks_us()
        n = _lib().moy_input_events(self._t, r, buf, cap)
        for i in range(n):
            e = buf[i]
            k = i * EV_FIELDS
            into[k + EV_T] = (ticks - ((clock - e.t_us) & 0xFFFFFFFF)) & _TICKS_US_MASK
            into[k + EV_SRC] = e.src
            into[k + EV_KIND] = e.kind
            into[k + EV_PROV] = e.prov
            into[k + EV_A] = e.a
            into[k + EV_ID] = e.id
            into[k + EV_B] = e.b - (1 << 32) if e.b & 0x80000000 else e.b
        return n

    def pending(self, r):
        """How many records reader `r` has waiting (a gap counting one)."""
        return _lib().moy_input_pending(self._t, r)

    def ring_source(self, name, prov, depth=EV_DEPTH):
        """A source that is its ring alone (a lease's, a device API's):
        a RingSource, until its close()."""
        h = _U32()
        _check(_lib().moy_input_ring_open(self._t, name.encode(), prov, depth, ctypes.byref(h)),
               "ring_source")
        return RingSource(self, h.value, prov)

    def radio(self, kind, up, why=0):
        """A radio's state (EV_NET: WiFi has an address; EV_BLE: the BLE host
        runs): True where it changed, and then posted to `radio_source()`'s
        ring. What a board's drivers call in C, and the host's stand-ins here."""
        changed = ctypes.c_bool()
        _check(_lib().moy_input_radio(self._t, kind, bool(up), why & 0xFFFFFFFF,
                                      ctypes.byref(changed)), "radio")
        return changed.value

    def radio_source(self):
        """The ring source "radio" whose records are the radios' changes,
        opened by the first ask: its handle."""
        h = _U32()
        _check(_lib().moy_input_radio_source(self._t, ctypes.byref(h)), "radio_source")
        return h.value

    def radio_up(self, kind):
        return bool(_lib().moy_input_radio_up(self._t, kind))

    def src_name(self, src):
        """The name of the source whose records carry `src`, or None."""
        buf = ctypes.create_string_buffer(32)
        if _lib().moy_input_src_name(self._t, src & 0xFFFF, buf, 32) != OK:
            return None
        return buf.value.decode()

    def player_count(self):
        return len(self.source_players())


class HostInputTable(InputTable):
    BUTTONS = HOST_NAMES


# The pointer a CART sees, resolved once for every tier: cart_api's touch() and
# the Lua snapshot read this one answer. ONE integer of P_* flags, because the
# snapshot has one slot to say all three things in; `click` and `down` are
# independent (a scripted tap raises the edge with the finger already lifted).
def pointer_state(inp, out):
    """Fill `out` as `[x, y, state, ms]` and return it; `ms` is always 0.

    A linked match has no pointer (only buttons cross the radio). Liveness is
    the pointer's own; the game-space publication (`inp.game_pointer`, #39)
    wins the coordinates where the console makes one."""
    out[2] = P_NONE
    if getattr(inp, "netplay_live", False):
        return out
    p = getattr(inp, "pointer", None)
    if p is None:
        return out
    if hasattr(p, "live") and not p.live():
        return out
    gp = getattr(inp, "game_pointer", None)
    if gp is not None:
        out[0], out[1] = gp[0], gp[1]
        out[2] = (P_LIVE | (P_CLICK if bool(gp[2]) else 0)
                  | (P_HELD if (len(gp) > 3 and gp[3]) else 0))
        out[3] = 0
        return out
    out[0], out[1] = p.x, p.y
    out[2] = (P_LIVE | (P_HELD if getattr(p, "down", False) else 0)
              | (P_CLICK if getattr(p, "click", False) else 0))
    out[3] = 0
    return out


_SLOT_C = []


def slots_frame(state, rows, n, w, h):
    """The frame's contacts into a cart's slots (moy_input.h, CART SLOTS):
    `state` the reader's SLOT_WORDS int32 (an array('i')), rows[i] [x, y,
    id, flags] in the cart's canvas, C_OUT marked by the reader."""
    if not _SLOT_C:
        _SLOT_C.append((_Contact * CONTACTS)())
    c = _SLOT_C[0]
    if n < 0 or n > CONTACTS or n > len(rows):
        raise ValueError("slots_frame: n")
    for i in range(n):
        r = rows[i]
        k = c[i]
        k.x = r[0]
        k.y = r[1]
        k.id = r[2]
        k.flags = r[3]
    _lib().moy_input_slots_frame((ctypes.c_int32 * SLOT_WORDS).from_buffer(state), c,
                                 n, int(w), int(h))


def slots_tick(state):
    """A tick read the slots (moy_input.h, CART SLOTS)."""
    _lib().moy_input_slots_tick((ctypes.c_int32 * SLOT_WORDS).from_buffer(state))


# -- the board's drivers ---------------------------------------------------------
#
# A board's `keyboard()`, `touch(w, h)` and `trackball()` are its drivers in the
# kernel (native/moy_input/moy_input_task.c); the host has none, so each is
# None, and `kick()` -- one pass of them, once a frame -- does nothing. `kernel()`
# is the drivers' table, the one a board's console reads.

def event(code, mods=0):
    """The key event of `code` typed with `mods` held."""
    return code | (mods << MODS_AT)


def keyboard():
    return None


def touch(w, h):
    return None


def trackball():
    return None


def ball_coast():
    """(coast, rate): the trackball's momentum as this build has it
    (moy_input.h's MOY_INPUT_BALL_COAST); 0 is none."""
    r = _I32()
    c = _lib().moy_input_ball_coast(ctypes.byref(r))
    return c, r.value


def kick():
    return None


def ble():
    return None


def task_stack_free():
    return 0


_KERNEL = [None]


def kernel():
    """The kernel's table (moy_input_kernel): the one the boards' drivers, the
    lease table's edge sources and a board's wakes share."""
    if _KERNEL[0] is None:
        _KERNEL[0] = InputTable(_lib().moy_input_kernel())
    return _KERNEL[0]


# The drivers' protocols over a bus a test supplies (native/moy_input/
# moy_drivers.h): the same C a board runs, driven through machine.I2C's shape --
# readfrom(addr, n), writeto(addr, buf), readfrom_mem(addr, reg, n, addrsize)
# -- so a fake that answers a keyboard or a touch controller drives the real
# protocol. A bus may also give ms() and us() clocks and sleep_ms(); without
# them the host's ticks are used and sleeps are skipped.

_I2C_CB = dict(_Ops._fields_)
_WRITE, _READ, _WREAD = _I2C_CB["write"], _I2C_CB["read"], _I2C_CB["write_read"]
_CLOCK, _SLEEP = _I2C_CB["ms"], _I2C_CB["sleep_ms"]


class Bus:
    """A machine.I2C-shaped object, as the drivers' C bus. A transfer that
    raises is a failed transfer, as on the board."""

    def __init__(self, i2c):
        self.i2c = i2c

        def write(_ctx, addr, src, n):
            try:
                i2c.writeto(addr, bytes(src[:n]))
                return 0
            except Exception:       # noqa: BLE001 -- a failed transfer
                return -1

        def read(_ctx, addr, dst, n):
            try:
                data = i2c.readfrom(addr, n)
            except Exception:       # noqa: BLE001
                return -1
            for i, b in enumerate(bytes(data)[:n]):
                dst[i] = b
            return 0

        def write_read(_ctx, addr, src, ns, dst, nd):
            reg = 0
            for i in range(ns):
                reg = (reg << 8) | src[i]
            try:
                data = i2c.readfrom_mem(addr, reg, nd, addrsize=8 * ns)
            except Exception:       # noqa: BLE001
                return -1
            for i, b in enumerate(bytes(data)[:nd]):
                dst[i] = b
            return 0

        def ms(_ctx):
            f = getattr(i2c, "ms", None)
            return (f() if f is not None else _ticks_ms()) & _TICKS_MASK

        def us(_ctx):
            f = getattr(i2c, "us", None)
            return (f() if f is not None else int(_ticks_ms() * 1000)) & 0xFFFFFFFF

        def sleep(_ctx, ms_):
            f = getattr(i2c, "sleep_ms", None)
            if f is not None:
                f(ms_)

        self._fns = (_WRITE(write), _READ(read), _WREAD(write_read), _CLOCK(ms),
                     _CLOCK(us), _SLEEP(sleep))
        self.ops = _Ops(*self._fns, None)


_PKBD = ctypes.POINTER(_Kbd)
_PTOUCH = ctypes.POINTER(_Touch)
_POPS = ctypes.POINTER(_Ops)
_RESET = ctypes.CFUNCTYPE(None, _P, _B)

_DRV_SIGS = (
    ("moy_kbd_buttons_for_key", [_I32], _U32),
    ("moy_kbd_pad_for_key", [_I32], _U32),
    ("moy_kbd_decode_raw", [ctypes.POINTER(_U8), _PU32, ctypes.POINTER(_I32)], None),
    ("moy_kbd_init", [_PKBD, _POPS, _P, _U32], None),
    ("moy_kbd_game_mode", [_PKBD, _B], None),
    ("moy_kbd_pass", [_PKBD, _POPS], None),
    ("moy_kbd_sizeof", [], ctypes.c_size_t),
    ("moy_kbd_raw_key", [ctypes.c_size_t, ctypes.POINTER(_U8), ctypes.POINTER(_U8),
                         ctypes.POINTER(_U8), ctypes.POINTER(_U8)], _I),
    ("moy_pad3_buttons", [_U8], _U32),
    ("moy_pad3_held", [_U8, _B, ctypes.POINTER(_U8)], _U32),
    ("moy_face_init", [ctypes.POINTER(_Face), _P, _U32, _U32], None),
    ("moy_face_probe", [ctypes.POINTER(_Face), _POPS], None),
    ("moy_face_pass", [ctypes.POINTER(_Face), _POPS], None),
    ("moy_face_sizeof", [], ctypes.c_size_t),
    ("moy_kb3_frame", [ctypes.POINTER(_U8), ctypes.POINTER(_U8)], _I),
    ("moy_touchdev_init", [_PTOUCH, _U8, _U8, ctypes.POINTER(_Map), _B, ctypes.c_float, _I32],
     None),
    ("moy_touchdev_probe", [_PTOUCH, _POPS], None),
    ("moy_gsl_init", [_PTOUCH, _POPS, _RESET, _P], _B),
    ("moy_touchdev_pass", [_PTOUCH, _POPS], None),
    ("moy_touchdev_poll", [_PTOUCH, _U32, ctypes.POINTER(_Pt)], None),
    ("moy_touchdev_sizeof", [], ctypes.c_size_t),
    ("moy_drv_sleep_ticks", [_U32, _U32], _U32),
    ("moy_touch_map", [ctypes.POINTER(_Map), _I32, _I32, ctypes.POINTER(_I32),
                       ctypes.POINTER(_I32)], None),
    ("moy_touch_map_turn", [ctypes.POINTER(_Map)], None),
    ("moy_touch_map_flip", [ctypes.POINTER(_Map)], None),
    ("moy_touch_held_init", [ctypes.POINTER(_Held), _B, _I32, _I32, ctypes.c_float, _I32],
     None),
    ("moy_touch_sample", [ctypes.POINTER(_Held), _I32, _I32, _U32, ctypes.POINTER(_Pt)], None),
    ("moy_touch_release", [ctypes.POINTER(_Held), ctypes.POINTER(_Pt)], None),
    ("moy_touch_hold", [ctypes.POINTER(_Held), _U32, ctypes.POINTER(_Pt)], None),
    ("moy_touch_contacts", [_P, ctypes.POINTER(_Contact)], _U8),
)

GT911, GSL3680, AXS, FT6X36 = 1, 2, 3, 4
KBD_ADDR = 0x55
KBD_HOLD_MS = 260
KBD_ERR_RUN = 10
TOUCH_HOLD_MS = 400
TOUCH_HOLD_MS_STREAM = 90


def buttons_for_key(key):
    """The button names a typed byte fires (an upper-case letter its lower's)."""
    bits = _lib().moy_kbd_buttons_for_key(key)
    return tuple(n for i, n in enumerate(NAMES) if bits & (1 << i))


def pad_for_key(key):
    """The pad buttons past A and B a typed byte presses for a game (moy_kbd.c)."""
    bits = _lib().moy_kbd_pad_for_key(key)
    return tuple(n for i, n in enumerate(NAMES) if bits & (1 << i))


def decode_raw(data):
    """Five matrix bytes -> (button names, key)."""
    d = (_U8 * 5)(*bytes(data)[:5])
    held, key = _U32(), _I32()
    _lib().moy_kbd_decode_raw(d, ctypes.byref(held), ctypes.byref(key))
    return tuple(n for i, n in enumerate(NAMES) if held.value & (1 << i)), key.value


def raw_keys():
    """The matrix table, (byte, bit, key, sym) in the order the decoder tests
    them: sym is the byte the key types with Sym held, 0 for the plain key's."""
    out = []
    got = [_U8() for _ in range(4)]
    while _lib().moy_kbd_raw_key(len(out), *(ctypes.byref(g) for g in got)):
        out.append(tuple(g.value for g in got))
    return tuple(out)


def tpad_paint(fb, stride, rows, nbufs):
    """The touch pad's changes as the kernel's front draws them
    (moy_tpad_paint) into `fb`, a writable RGB565 buffer `stride` pixels a
    row and `rows` tall, for a compositor keeping `nbufs` buffers: the rects
    written, (x, y, w, h) each."""
    d = _lib()
    d.moy_tpad_paint.argtypes = [ctypes.c_void_p, _I, _I, _I, ctypes.c_void_p]
    d.moy_tpad_paint.restype = _I
    mv = memoryview(fb).cast("B")
    px = (ctypes.c_char * len(mv)).from_buffer(mv)
    out = (ctypes.c_int16 * 12)()
    n = d.moy_tpad_paint(px, int(stride), int(rows), int(nbufs), out)
    return [tuple(out[4 * i:4 * i + 4]) for i in range(n)]


class _Fields:
    """Attribute access onto a driver's C struct, by its field names."""

    def __getattr__(self, name):
        s = self.__dict__.get("_s")
        if s is not None and name in s._names:
            return getattr(s.contents if hasattr(s, "contents") else s, name)
        raise AttributeError(name)

    def __setattr__(self, name, value):
        s = self.__dict__.get("_s")
        if s is not None and name in s._names:
            setattr(s, name, value)
        else:
            object.__setattr__(self, name, value)


class KbdDriver(_Fields):
    """The T-Deck keyboard's driver (moy_kbd.c) over `i2c`, writing `table`'s
    "kbd" source. pass_() is one input-task pass; set_game_mode queues the flip."""

    def __init__(self, table, i2c):
        assert _lib().moy_kbd_sizeof() == ctypes.sizeof(_Kbd)
        self.__dict__["_s"] = _Kbd()
        self._s._names = {f[0] for f in _Kbd._fields_}
        self.bus = Bus(i2c)
        self.state = table
        self.source = table.source("kbd")
        _lib().moy_kbd_init(ctypes.byref(self._s), ctypes.byref(self.bus.ops), table._t,
                            self.source.h)

    def pass_(self):
        _lib().moy_kbd_pass(ctypes.byref(self._s), ctypes.byref(self.bus.ops))

    def set_game_mode(self, on):
        _lib().moy_kbd_game_mode(ctypes.byref(self._s), bool(on))

    @property
    def RAW_GAME_MODE(self):
        return self._s.raw_game

    @RAW_GAME_MODE.setter
    def RAW_GAME_MODE(self, on):
        self._s.raw_game = bool(on)


def pad3_buttons(raw):
    """The Faces Gamepad3's byte (active low) as the button names it holds."""
    bits = _lib().moy_pad3_buttons(raw)
    return tuple(n for i, n in enumerate(NAMES) if bits & (1 << i))


def pad3_held(raw, game=False):
    """The held names of the Gamepad3's byte with Select as the shift, from
    nothing consumed (FaceDriver keeps that across passes)."""
    bits = _lib().moy_pad3_held(raw, bool(game), ctypes.byref(_U8(0)))
    return tuple(n for i, n in enumerate(NAMES) if bits & (1 << i))


KB3_NONE, KB3_KEYS, KB3_BAD = 0, 1, 2


def kb3_frame(data):
    """Ten bytes read from a Keyboard3 -> (KB3_NONE, KB3_KEYS or KB3_BAD, the
    T-Deck's five matrix bytes: a frame's alone, else as they stood, 0xA5)."""
    d = (_U8 * 5)(*[0xA5] * 5)
    r = _lib().moy_kb3_frame((_U8 * 10)(*data), d)
    return r, bytes(d)


class FaceDriver(_Fields):
    """The Faces bus's driver (moy_face.c) over `i2c`, a Gamepad3 writing
    `table`'s "pad" source and a Keyboard3 its "kbd" source: probe() it,
    pass_() is one input-task pass, ungated until `gate` is set."""

    def __init__(self, table, i2c):
        assert _lib().moy_face_sizeof() == ctypes.sizeof(_Face)
        self.__dict__["_s"] = _Face()
        self._s._names = {f[0] for f in _Face._fields_}
        self.bus = Bus(i2c)
        self.pad = table.source("pad")
        self.kbd = table.source("kbd")
        _lib().moy_face_init(ctypes.byref(self._s), table._t, self.pad.h, self.kbd.h)

    def probe(self):
        _lib().moy_face_probe(ctypes.byref(self._s), ctypes.byref(self.bus.ops))

    def pass_(self):
        _lib().moy_face_pass(ctypes.byref(self._s), ctypes.byref(self.bus.ops))


class TouchDriver(_Fields):
    """A touch controller's driver (moy_touchdev.c) over `i2c`: probe() it,
    pass_() is one input-task pass, poll() the frame's sample, (x, y, edge) or
    None, with `fresh` beside it."""

    def __init__(self, i2c, kind, w, h, addr=0, swap_xy=False, flip_x=False, flip_y=False,
                 raw_w=0, raw_h=0, raw_x0=0, raw_y0=0, yx=False, clear_first=False,
                 extrapolate=False, damp=0.5, hold_ms=TOUCH_HOLD_MS, fw=None,
                 edge_w=0, edge_h=0, edges=None):
        assert _lib().moy_touchdev_sizeof() == ctypes.sizeof(_Touch)
        self.__dict__["_s"] = _Touch()
        self._s._names = {f[0] for f in _Touch._fields_}
        self.bus = Bus(i2c)
        m = _edged(_Map(w, h, raw_w, raw_h, raw_x0, raw_y0, swap_xy, flip_x, flip_y,
                        edge_w, edge_h), edges)
        _lib().moy_touchdev_init(ctypes.byref(self._s), kind, addr, ctypes.byref(m),
                                 extrapolate, damp, hold_ms)
        self._s.yx = yx
        self._s.clear_first = clear_first
        if fw is not None:
            self._fw = ctypes.create_string_buffer(bytes(fw), len(fw))
            self._s.fw = ctypes.cast(self._fw, _P)
            self._s.fw_len = len(fw)
        self._pt = _Pt()

    def probe(self):
        _lib().moy_touchdev_probe(ctypes.byref(self._s), ctypes.byref(self.bus.ops))

    def gsl_init(self, reset):
        """The GSL3680's bring-up; `reset(before)` pulses or releases the pins."""
        self._reset = _RESET(lambda _ctx, before: reset(bool(before)))
        return _lib().moy_gsl_init(ctypes.byref(self._s), ctypes.byref(self.bus.ops),
                                   self._reset, None)

    def pass_(self):
        _lib().moy_touchdev_pass(ctypes.byref(self._s), ctypes.byref(self.bus.ops))

    def palm(self, small=0, large=0, near=0):
        """The palm rejection's bounds (moy_touch.h), as a board's
        MOY_INPUT_TOUCH_SMALL, _LARGE and _NEAR set them, with `always` as
        the board task sets it beside them."""
        self._s.set.palm = _Palm(small, large, near, True)

    @property
    def max(self):
        return self._s.set.max

    @property
    def contacts(self):
        """Every contact, rejected ones too: (x, y, id, size, flags), the
        size None where the chip reports none."""
        st = self._s.set
        return [(c.x, c.y, c.id, None if c.size == 0xFFFF else c.size, c.flags)
                for c in st.c[:st.n]]

    def table_contacts(self):
        """What the frame hands the input table: (x, y, id, flags) each,
        rejected contacts left out."""
        buf = (_Contact * CONTACTS)()
        n = _lib().moy_touch_contacts(ctypes.byref(self._s.set), buf)
        return [(buf[i].x, buf[i].y, buf[i].id, buf[i].flags) for i in range(n)]

    def poll(self, now=None):
        if now is None:
            now = self.bus._fns[3](None)
        _lib().moy_touchdev_poll(ctypes.byref(self._s), now & _TICKS_MASK,
                                 ctypes.byref(self._pt))
        p = self._pt
        return (p.x, p.y, p.edge) if p.down else None

    @property
    def fresh(self):
        return self._s.held.fresh

    @property
    def cancel(self):
        """The last poll let the pointer go because its contact was rejected."""
        return self._pt.cancel

    @property
    def raw(self):
        return (self._s.raw_x, self._s.raw_y) if self._s.has_raw else None


class HeldPoint:
    """The no-news contract (moy_touch.h) on its own: sample, release, hold."""

    def __init__(self, extrapolate=False, w=0, h=0, damp=1.0, hold_ms=TOUCH_HOLD_MS):
        self._h = _Held()
        self._pt = _Pt()
        _lib().moy_touch_held_init(ctypes.byref(self._h), extrapolate, w, h, damp, hold_ms)

    def _out(self):
        p = self._pt
        return (p.x, p.y, p.edge) if p.down else None

    def sample(self, x, y, now=None):
        _lib().moy_touch_sample(ctypes.byref(self._h), x, y,
                                (_now() if now is None else now) & _TICKS_MASK,
                                ctypes.byref(self._pt))
        return self._out()

    def release(self):
        _lib().moy_touch_release(ctypes.byref(self._h), ctypes.byref(self._pt))
        return None

    def hold(self, now=None):
        _lib().moy_touch_hold(ctypes.byref(self._h),
                              (_now() if now is None else now) & _TICKS_MASK,
                              ctypes.byref(self._pt))
        return self._out()

    @property
    def fresh(self):
        return self._h.fresh

    @property
    def down(self):
        return self._h.down


def _edged(m, edges):
    """`m` with THE EDGES' bands (moy_touch.h): four edges of (bound, gain)."""
    for k, bands in enumerate(edges or ()):
        for i, (at, gain) in enumerate(bands):
            m.edges[k].at[i] = at
            m.edges[k].gain[i] = gain
    return m


def map_point(x, y, w, h, swap, flip_x, flip_y, raw_w=0, raw_h=0, raw_x0=0, raw_y0=0,
              edge_w=0, edge_h=0, edges=None, turned=False, flipped=False):
    """A controller's raw point onto the glass: stretch the edges, swap,
    scale, flip, clamp. `edges` as the driver's `edges` takes them;
    `turned`, onto a screen turned a quarter from the one the knobs map
    onto, `w` x `h` the turned one's (moy_touch_map_turn); `flipped`, onto
    it the other way up (moy_touch_map_flip)."""
    m = _edged(_Map(w, h, raw_w or 0, raw_h or 0, raw_x0, raw_y0, swap, flip_x, flip_y,
                    edge_w, edge_h), edges)
    if turned:
        _lib().moy_touch_map_turn(ctypes.byref(m))
    if flipped:
        _lib().moy_touch_map_flip(ctypes.byref(m))
    ox, oy = _I32(), _I32()
    _lib().moy_touch_map(ctypes.byref(m), x, y, ctypes.byref(ox), ctypes.byref(oy))
    return ox.value, oy.value


# -- the BLE keyboard central's machine (native/moy_input/moy_hid.c) ----------------
#
# The machine without a radio: `stack` is the test's fake of NimBLE -- scan(picker),
# scan_stop(), connect(addr), disconnect(conn), pair(conn), disc_svcs(conn),
# disc_chrs(conn, start, end), disc_dscs(conn, start, end), write(conn, handle,
# data, response), read(conn, handle) (a fake without it refuses every read),
# forget_bonds(), forget_bond(addr), save(machine) and ms() -- each request
# returning 0 when it went out; the test feeds the stack's events back through
# the on_* methods, as NimBLE's host task does on a board.

HID_STATES = ("off", "disabled", "idle", "scanning", "found", "connecting", "pairing",
              "discovering", "subscribe-retry", "ready", "choose")
HID_SERVICE, HID_BOOT_KBD, HID_REPORT, HID_PROTOCOL, HID_CCCD = (0x1812, 0x2A22, 0x2A4D,
                                                                 0x2A4E, 0x2902)
HID_BOOT_MOUSE = 0x2A33
HID_NOTIFY = 0x10


def _addr(a):
    return _Addr(a[0], (_U8 * 6)(*bytes(a[1])))


_PADDR = ctypes.POINTER(_Addr)
_HID_CB = dict(_HidOps._fields_)
_H_SCAN, _H_CTX, _H_CONNECT = _HID_CB["scan"], _HID_CB["scan_stop"], _HID_CB["connect"]
_H_CONN, _H_RANGE, _H_WRITE = _HID_CB["disconnect"], _HID_CB["disc_chrs"], _HID_CB["write"]
_H_VOID, _H_SAVE = _HID_CB["forget_bonds"], _HID_CB["save"]
_H_BOND, _H_READ = _HID_CB["forget_bond"], _HID_CB["read"]


_PHID = _P
_U16 = ctypes.c_uint16
_HID_SIGS = (
    ("moy_hid_sizeof", [], ctypes.c_size_t),
    ("moy_hid_init", [_PHID, ctypes.POINTER(_HidOps), _P, _U32], None),
    ("moy_hid_load", [_PHID, _B, ctypes.POINTER(_Peer), _U8], None),
    ("moy_hid_budget", [_PHID, _U8, _U8], None),
    ("moy_hid_forget_peer", [_PHID, _PADDR], _B),
    ("moy_hid_peer", [_PHID, _U8, _PADDR, ctypes.c_char_p, ctypes.POINTER(_U8)], _B),
    ("moy_hid_started", [_PHID, _B, ctypes.c_char_p], None),
    ("moy_hid_stopped", [_PHID], None),
    ("moy_hid_moves", [_PHID, _B, _B, _B], _B),
    ("moy_hid_tick", [_PHID], None),
    ("moy_hid_set_enabled", [_PHID, _B], None),
    ("moy_hid_discover", [_PHID], None),
    ("moy_hid_pick", [_PHID, _PADDR], _B),
    ("moy_hid_forget", [_PHID], None),
    ("moy_hid_scan", [_PHID], _B),
    ("moy_hid_on_scan_result", [_PHID, _PADDR, ctypes.c_int8, ctypes.c_char_p, ctypes.c_size_t],
     None),
    ("moy_hid_on_scan_done", [_PHID], None),
    ("moy_hid_on_connect", [_PHID, _U16, _PADDR], None),
    ("moy_hid_on_connect_failed", [_PHID], None),
    ("moy_hid_on_disconnect", [_PHID, _U16], None),
    ("moy_hid_on_svc", [_PHID, _U16, _U16, _U16, _U16], None),
    ("moy_hid_on_svc_done", [_PHID, _U16, _I], None),
    ("moy_hid_on_chr", [_PHID, _U16, _U16, _U16, _U8, _U16], None),
    ("moy_hid_on_chr_done", [_PHID, _U16, _I], None),
    ("moy_hid_on_dsc", [_PHID, _U16, _U16, _U16], None),
    ("moy_hid_on_dsc_done", [_PHID, _U16, _I], None),
    ("moy_hid_on_write_done", [_PHID, _U16, _U16, _I], None),
    ("moy_hid_on_read", [_PHID, _U16, _U16, ctypes.c_char_p, ctypes.c_size_t, _I], None),
    ("moy_hid_is_pad", [_PHID], _B),
    ("moy_hid_pads", [_PHID], _U32),
    ("moy_hid_on_notify", [_PHID, _U16, _U16, ctypes.c_char_p, ctypes.c_size_t], None),
    ("moy_hid_on_conn_update", [_PHID, _U16, _U16, _I], None),
    ("moy_hid_on_enc_change", [_PHID, _U16, _B, _B], None),
    ("moy_hid_frame", [_PHID], None),
    ("moy_hid_set_player", [_PHID, ctypes.c_int8], None),
    ("moy_hid_state", [_PHID], _U8),
    ("moy_hid_text", [_PHID, _I], ctypes.c_char_p),
    ("moy_hid_int", [_PHID, _I], _I32),
    ("moy_hid_dev", [_PHID, _U8, _PADDR, ctypes.c_char_p, ctypes.POINTER(ctypes.c_int8)], _B),
    ("moy_hid_pref", [_PHID, _PADDR], _B),
    ("moy_hid_adv_has_hid", [ctypes.c_char_p, ctypes.c_size_t], _B),
    ("moy_hid_adv_name", [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t],
     ctypes.c_size_t),
    ("moy_hid_decode", [ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(_U8),
                        ctypes.POINTER(_U8), ctypes.POINTER(_U8)], _B),
    ("moy_hid_event", [_U8, _U8, _B], _I32),
    ("moy_hid_keycode", [_U8, _U8, _B], _I32),
    ("moy_hid_buttons_for_key", [_I32, _B], _U32),
    ("moy_hid_pointer", [_PHID, _P, _U32], _B),
)
_DRV_SIGS = _DRV_SIGS + _HID_SIGS


def adv_has_hid(adv):
    adv = bytes(adv)
    return _lib().moy_hid_adv_has_hid(adv, len(adv))


def adv_name(adv):
    adv = bytes(adv)
    out = ctypes.create_string_buffer(32)
    n = _lib().moy_hid_adv_name(adv, len(adv), out, 32)
    return out.value.decode() if n else None


def decode_report(report):
    """A boot-shaped report -> (modifiers, usages), or None for another layout."""
    r = bytes(report)
    mods, keys, n = _U8(), (_U8 * 6)(), _U8()
    if not _lib().moy_hid_decode(r, len(r), ctypes.byref(mods), keys, ctypes.byref(n)):
        return None
    return mods.value, tuple(keys[i] for i in range(n.value))


def usage_to_keycode(usage, modifiers=0, caps=False):
    return _lib().moy_hid_keycode(usage, modifiers, caps)


def hid_buttons_for_key(key, cart=True):
    """The buttons a typed byte presses; `cart`, a game owns the keys."""
    bits = _lib().moy_hid_buttons_for_key(key, bool(cart))
    return tuple(n for i, n in enumerate(NAMES) if bits & (1 << i))


class HidMachine:
    """The central's machine over `stack`, writing `table`'s "ble" source:
    `links` connected at once and `peers` paired (the board's budget,
    moy_hid_budget), `paired` the saved list of (address, name)."""

    def __init__(self, table, stack, enabled=True, paired=(), links=4, peers=4):
        lib = _lib()
        self._buf = ctypes.create_string_buffer(lib.moy_hid_sizeof())
        self.h = ctypes.cast(self._buf, _P)
        self.stack = stack
        self.table = table
        self.src = table.source("ble")

        def call(name, *a):
            r = getattr(stack, name)(*a)
            return 0 if r is None else int(r)

        self._fns = (
            _H_SCAN(lambda _c, picker: call("scan", bool(picker))),
            _H_CTX(lambda _c: call("scan_stop")),
            _H_CONNECT(lambda _c, a: call("connect", (a.contents.type, bytes(a.contents.a)))),
            _H_CONN(lambda _c, conn: call("disconnect", conn)),
            _H_CONN(lambda _c, conn: call("pair", conn)),
            _H_CONN(lambda _c, conn: call("disc_svcs", conn)),
            _H_RANGE(lambda _c, conn, s, e: call("disc_chrs", conn, s, e)),
            _H_RANGE(lambda _c, conn, s, e: call("disc_dscs", conn, s, e)),
            _H_WRITE(lambda _c, conn, h, src, n, rsp: call("write", conn, h, bytes(src[:n]),
                                                           bool(rsp))),
            _H_READ(lambda _c, conn, h: call("read", conn, h) if hasattr(stack, "read") else -1),
            _H_VOID(lambda _c: call("forget_bonds")),
            _H_BOND(lambda _c, a: call("forget_bond", (a.contents.type, bytes(a.contents.a)))),
            _H_SAVE(lambda _c, _h: call("save", self)),
            _CLOCK(lambda _c: int(stack.ms()) & _TICKS_MASK),
        )
        self.ops = _HidOps(*self._fns, None)
        lib.moy_hid_init(self.h, ctypes.byref(self.ops), table._t, self.src.h)
        lib.moy_hid_budget(self.h, links, peers)
        rows = (_Peer * max(1, len(paired)))()
        for i, (addr, name) in enumerate(paired):
            rows[i].addr = _addr(addr)
            rows[i].name = name.encode()[:23]
        lib.moy_hid_load(self.h, enabled, rows, len(paired))

    def __getattr__(self, name):
        if name.startswith("on_") or name in ("tick", "discover", "forget", "frame",
                                               "stopped"):
            fn = getattr(_lib(), "moy_hid_" + name)
            return lambda *a: fn(self.h, *a)
        raise AttributeError(name)

    def started(self, ok=True, why=None):
        _lib().moy_hid_started(self.h, ok, (why or "").encode())

    def moves(self, beside=True, game=False, page=False):
        return _lib().moy_hid_moves(self.h, beside, game, page)

    def scan(self):
        return _lib().moy_hid_scan(self.h)

    def set_enabled(self, on):
        _lib().moy_hid_set_enabled(self.h, bool(on))

    def pick(self, addr):
        a = _addr(addr)
        return _lib().moy_hid_pick(self.h, ctypes.byref(a))

    def forget_peer(self, addr):
        a = _addr(addr)
        return _lib().moy_hid_forget_peer(self.h, ctypes.byref(a))

    def set_player(self, slot):
        _lib().moy_hid_set_player(self.h, slot)

    def scan_result(self, addr, rssi, adv):
        a = _addr(addr)
        adv = bytes(adv)
        _lib().moy_hid_on_scan_result(self.h, ctypes.byref(a), rssi, adv, len(adv))

    def connected(self, conn, addr):
        a = _addr(addr)
        _lib().moy_hid_on_connect(self.h, conn, ctypes.byref(a))

    def read_done(self, conn, handle, value, status=0):
        """A read's whole value (or its failure), as NimBLE's long read ends."""
        v = bytes(value)
        _lib().moy_hid_on_read(self.h, conn, handle, v, len(v), status)

    def pad(self):
        """Whether a ready link is a pad (its map holds one), the board's
        `moy_input.ble().pad()`."""
        return bool(_lib().moy_hid_is_pad(self.h))

    def pads(self):
        """The pads linked, the board's `moy_input.ble().pads()`: bit k pad
        source k ("blepad", "blepad2"), bit 2 a pad read into "ble"."""
        return _lib().moy_hid_pads(self.h)

    def notify(self, conn, handle, report):
        r = bytes(report)
        _lib().moy_hid_on_notify(self.h, conn, handle, r, len(r))

    @property
    def state(self):
        return HID_STATES[_lib().moy_hid_state(self.h)]

    def _int(self, which):
        return _lib().moy_hid_int(self.h, which)

    enabled = property(lambda self: bool(self._int(0)))
    protocol = property(lambda self: (None, "boot", "report")[self._int(1)])
    conn = property(lambda self: self._int(2))
    notify_count = property(lambda self: self._int(3))
    available = property(lambda self: bool(self._int(5)))
    caps = property(lambda self: bool(self._int(6)))
    links_up = property(lambda self: self._int(8))
    budget = property(lambda self: (self._int(9), self._int(11)))

    @property
    def name(self):
        return _lib().moy_hid_text(self.h, 0).decode() or None

    @property
    def error(self):
        return _lib().moy_hid_text(self.h, 1).decode() or None

    @property
    def preferred(self):
        a = _Addr()
        return (a.type, bytes(a.a)) if _lib().moy_hid_pref(self.h, ctypes.byref(a)) else None

    def apply_mouse(self, pointer):
        """The mouse's frame on the source and `pointer` (moy_hid_pointer):
        True while a mouse is connected. Before begin_frame."""
        return _lib().moy_hid_pointer(self.h, ctypes.byref(pointer), _now())

    def paired(self):
        """((address, name, link state), ...): the paired list, each with its
        link's state ("off" with none)."""
        out = []
        a, name, link = _Addr(), ctypes.create_string_buffer(32), _U8()
        i = 0
        while _lib().moy_hid_peer(self.h, i, ctypes.byref(a), name, ctypes.byref(link)):
            out.append(((a.type, bytes(a.a)), name.value.decode(), HID_STATES[link.value]))
            i += 1
        return out

    def devices(self):
        out = []
        a, name, rssi = _Addr(), ctypes.create_string_buffer(32), ctypes.c_int8()
        for i in range(self._int(4)):
            _lib().moy_hid_dev(self.h, i, ctypes.byref(a), name, ctypes.byref(rssi))
            out.append(((a.type, bytes(a.a)), name.value.decode(), rssi.value))
        return out
