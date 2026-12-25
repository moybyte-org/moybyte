"""The 2D event world on CPython, by ctypes: the module `moy_world` as the
boards and the desktop MicroPython import it (native/moy_world/modmoy_world.c),
name for name, over the same C (native/moy_world/moy_world.c) in the host's one
library. An actor is the core's handle in an object here, one object a live
handle, so `is` answers as it does where the handle is a value."""

import ctypes
import os
import weakref

import face_ctypes
import native_build
from moy_world_face import (moy_world_cfg_t as _Cfg, moy_wval_t as _Val, moy_world_draw_t as _Draw,
                            moy_world_call_t as _Call, moy_world_look_t as _Look, moy_world_stats_t as _Stats)

_DIR = os.path.join(native_build.ROOT, "native", "moy_world")
PART = native_build.Part("world", ("moy_world.h", "moy_world.c"),
                         (_DIR, os.path.join(native_build.ROOT, "native", "moy_kernel")))

_I, _U, _S, _P, _B = ctypes.c_int, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_bool
_I32 = ctypes.c_int32
_V = ctypes.POINTER(_Val)
_UP = ctypes.POINTER(_U)


_Walk = ctypes.c_uint32 * 3             # moy_walk_t: the core's cursor, opaque
_WP = ctypes.POINTER(_Walk)
_SIGS = (
    ("moy_world_new", [ctypes.POINTER(_Cfg)], _P),
    ("moy_world_free", [_P], None),
    ("moy_world_bytes", [_P], _U),
    ("moy_world_error", [_P], _S),
    ("moy_world_kind", [_P, _S], _I),
    ("moy_world_kind_set", [_P, _I, _S, _V], _I),
    ("moy_world_kind_done", [_P, _I], _I),
    ("moy_world_kind_name", [_P, _I], _S),
    ("moy_world_field", [_S], _I),
    ("moy_world_spawn", [_P, _S, _I32, _I32], _U),
    ("moy_world_place", [_P, _S, _I32, _I32, _I, _I], _U),
    ("moy_world_remove", [_P, _U], None),
    ("moy_world_slot", [_P, _U], _I),
    ("moy_world_slot_of", [_P, _U], _I),
    ("moy_world_ghost", [_P, _U], _I),
    ("moy_world_at", [_P, _I], _U),
    ("moy_world_slot_kind", [_P, _I], _I),
    ("moy_world_top", [_P], _I),
    ("moy_world_get", [_P, _I, _I, _V], None),
    ("moy_world_set", [_P, _I, _I, _V], _I),
    ("moy_world_units", [_V, ctypes.POINTER(_I32)], _B),
    ("moy_world_move", [_P, _U, _I32, _I32], None),
    ("moy_world_forward", [_P, _U, _I32], None),
    ("moy_world_turn", [_P, _U, _I32], None),
    ("moy_world_face", [_P, _U, _U], None),
    ("moy_world_count", [_P, _S], _I),
    ("moy_world_touching", [_P, _U, _S, _UP], _I),
    ("moy_world_overlap", [_P, _U, _U], _B),
    ("moy_world_nearest", [_P, _U, _S, _I32, _UP], _I),
    ("moy_world_cast", [_P, _I32, _I32, _I32, _I32, ctypes.POINTER(_B)], _U),
    ("moy_world_solid", [_P, _I32, _I32, _U, _S, _UP], _I),
    ("moy_world_roof", [_P, _I32, _I32, ctypes.POINTER(_I32)], _B),
    ("moy_world_on_floor", [_P, _U], _B),
    ("moy_world_walk", [_P, _WP, _S], _I),
    ("moy_world_walk_within", [_P, _WP, _U, _I32, _S], _I),
    ("moy_world_walk_next", [_P, _WP], _U),
    ("moy_world_on", [_P, _S, _S, _S], _I),
    ("moy_world_send", [_P, _S], _I),
    ("moy_world_timer", [_P, _U, _B, ctypes.c_float, _S, _B], _I),
    ("moy_world_pause", [_P, _B], None),
    ("moy_world_step_once", [_P], None),
    ("moy_world_reset", [_P], None),
    ("moy_world_begin", [_P, _I], None),
    ("moy_world_level", [_P, _P, _I, _I, _P], None),
    ("moy_world_press", [_P, _I, _U], None),
    ("moy_world_button", [_S], _I),
    ("moy_world_step", [_P], _I),
    ("moy_world_next", [_P, ctypes.POINTER(_Call)], _B),
    ("moy_world_line", [_P, ctypes.POINTER(_Call), _S, ctypes.c_size_t], _I),
    ("moy_world_stats", [_P, ctypes.POINTER(_Stats)], None),
    ("moy_world_draw", [_P, ctypes.POINTER(_Draw), _P, _I, ctypes.POINTER(_I)], _I),
    ("moy_world_look", [_P, ctypes.POINTER(_Draw), ctypes.POINTER(_Look)], None),
    ("moy_world_turned", [ctypes.POINTER(_Look), _P, _P, _I, ctypes.POINTER(_I), ctypes.POINTER(_I)], _I),
    ("moy_world_box", [_P, _I, ctypes.POINTER(_I), _S, ctypes.c_size_t], _B),
    ("moy_world_digest", [_P], _U),
    ("moy_world_mix", [_I, _S, _V], _U),
)

_NONE, _BOOL, _INT, _NUM, _TEXT, _OTHER = range(6)
_PRESS = 7
_OWN = 16
_NOW = [None]


def _lib():
    return face_ctypes.lib(_SIGS)


def _text(v):
    if not isinstance(v, str):
        raise TypeError("can't convert %s to str" % type(v).__name__)
    return v.encode()


def _value(v):
    if v is None:
        return _Val(_NONE)
    if isinstance(v, bool):
        return _Val(_BOOL, int(v))
    if isinstance(v, int) and -(1 << 30) <= v < 1 << 30:
        return _Val(_INT, v)
    if isinstance(v, (int, float)):
        return _Val(_NUM, 0, float(v))
    if isinstance(v, str):
        return _Val(_TEXT, 0, 0.0, v.encode())
    return _Val(_OTHER)


def _number(f):
    """A whole number as an int, so a cart prints it as one."""
    return int(f) if f == int(f) and abs(f) < 1 << 29 else f


def _units(v):
    out = _I32()
    if isinstance(v, bool) or not isinstance(v, (int, float)) \
            or not _lib().moy_world_units(_value(v), out):
        raise TypeError("a number is needed")
    return out.value


class World:
    def __init__(self, w, stage, cap):
        self.w = w
        self.stage = stage
        self.cap = cap
        self.own = {}                   # a kind's index -> [(field, first value)]
        self.col = []                   # a field's value by slot
        self.actors = weakref.WeakValueDictionary()
        self.at = _Draw()
        self.level = None
        self.free = weakref.finalize(self, _lib().moy_world_free, w)


def _now():
    o = _NOW[0]
    if o is None or o.w is None:
        raise RuntimeError("no world runs")
    return o


def _refuse(o):
    raise ValueError(_lib().moy_world_error(o.w).decode())


class Actor:
    __slots__ = ("_h", "__weakref__")

    def __hash__(self):
        return self._h

    def __eq__(self, other):
        return isinstance(other, Actor) and other._h == self._h

    def __repr__(self):
        o = _NOW[0]
        s = _lib().moy_world_slot(o.w, self._h) if o is not None and o.w is not None else -1
        if s < 0:
            return "<removed actor>"
        return "<%s %d>" % (_kind_name(o, s), s)

    def __getattr__(self, name):
        if name[:2] == "__":
            raise AttributeError(name)
        o = _now()
        d = _lib()
        s = d.moy_world_slot(o.w, self._h)
        f = d.moy_world_field(name.encode())
        if s < 0:
            if name == "live":
                return False
            s = d.moy_world_ghost(o.w, self._h)
        if s < 0:
            raise ValueError("reading .%s: this actor was removed" % name)
        if f < 0:
            return o.col[_own(o, s, name)][s]
        v = _Val()
        d.moy_world_get(o.w, s, f, v)
        return None if v.t == _NONE else _number(v.f) if v.t == _NUM else v.i != 0 if v.t == _BOOL else v.s.decode() if v.t == _TEXT else v.i

    def __setattr__(self, name, to):
        o = _now()
        s = _lib().moy_world_slot(o.w, self._h)
        if s >= 0:
            _set(o, s, name, to)


def _kind_name(o, s):
    d = _lib()
    return d.moy_world_kind_name(o.w, d.moy_world_slot_kind(o.w, s)).decode()


def _own(o, s, name):
    for i, (n, _first) in enumerate(o.own.get(_lib().moy_world_slot_kind(o.w, s), ())):
        if n == name:
            return i
    raise AttributeError("the kind \"%s\" declares no field '%s'" % (_kind_name(o, s), name))


def _set(o, s, name, to):
    d = _lib()
    f = d.moy_world_field(name.encode())
    if f < 0:
        o.col[_own(o, s, name)][s] = to
    elif d.moy_world_set(o.w, s, f, _value(to)) != 0:
        _refuse(o)


def _actor(o, h):
    if not h:
        return None
    a = o.actors.get(h)
    if a is None:
        a = Actor.__new__(Actor)
        object.__setattr__(a, "_h", h)
        o.actors[h] = a
    return a


def _handle(a):
    if type(a) is not Actor:
        raise TypeError("an actor is needed, not %s" % type(a).__name__)
    return a._h


def open(actors, events, solid, side, bounds, w, h, stage):  # noqa: A001 -- the module's name
    cfg = _Cfg(actors, events, solid, bool(side), bounds is not None, tuple(bounds or (0, 0, 0, 0)), w, h)
    p = _lib().moy_world_new(cfg)
    if not p:
        raise MemoryError("no memory for the world")
    _NOW[0] = o = World(p, stage, actors)
    return o


def close(o):
    if o.w is not None:
        o.w = o.level = None
        o.free()
    if _NOW[0] is o:
        _NOW[0] = None


def use(o):
    _NOW[0] = o


def kind(name, /, **props):
    o = _now()
    d = _lib()
    k = d.moy_world_kind(o.w, _text(name))
    if k < 0:
        _refuse(o)
    own = o.own[k] = []
    for p, to in props.items():
        if p == "groups" and not isinstance(to, (list, tuple)):
            raise TypeError("object '%s' isn't a tuple or list" % type(to).__name__)
        for one in to if p == "groups" else (to,):
            v = _value(one)
            got = d.moy_world_kind_set(o.w, k, p.encode(), v)
            if got < 0:
                _refuse(o)
            if got:
                continue
            if v.t == _OTHER:
                raise ValueError("world.kind(\"%s\"): %s starts as a number, a text, True, False or None"
                                 % (name, p))
            if len(own) >= _OWN:
                raise ValueError("world.kind(\"%s\"): a kind declares at most %d fields" % (name, _OWN))
            if len(own) == len(o.col):
                o.col.append([None] * o.cap)
            own.append((p, to))
    if d.moy_world_kind_done(o.w, k) != 0:
        _refuse(o)


def _born(o, h):
    if not h:
        _refuse(o)
    d = _lib()
    s = d.moy_world_slot_of(o.w, h)
    for i, (_n, first) in enumerate(o.own.get(d.moy_world_slot_kind(o.w, s), ())):
        o.col[i][s] = first
    return s


def spawn(kind, x, y, /, **fields):  # noqa: A002 -- the cart's name for it
    o = _now()
    h = _lib().moy_world_spawn(o.w, _text(kind), _units(x), _units(y))
    s = _born(o, h)
    for k, v in fields.items():
        _set(o, s, k, v)
    return _actor(o, h)


def place(tag, x, y, tile, flip):
    o = _now()
    h = _lib().moy_world_place(o.w, _text(tag), _units(x), _units(y), tile, flip)
    _born(o, h)
    return _actor(o, h)


def remove(a):
    _lib().moy_world_remove(_now().w, _handle(a))


def reset():
    _lib().moy_world_reset(_now().w)


def move(a, dx, dy):
    _lib().moy_world_move(_now().w, _handle(a), _units(dx), _units(dy))


def forward(a, n):
    _lib().moy_world_forward(_now().w, _handle(a), _units(n))


def turn(a, steps):
    _lib().moy_world_turn(_now().w, _handle(a), _units(steps))


def face(a, to):
    _lib().moy_world_face(_now().w, _handle(a), _handle(to))


def count(kind):  # noqa: A002
    o = _now()
    n = _lib().moy_world_count(o.w, _text(kind))
    if n < 0:
        _refuse(o)
    return n


def touching(a, b):
    o = _now()
    got = _U()
    if type(b) is Actor:
        return b if _lib().moy_world_overlap(o.w, _handle(a), b._h) else None
    if _lib().moy_world_touching(o.w, _handle(a), _text(b), got) != 0:
        _refuse(o)
    return _actor(o, got.value)


def nearest(a, kind, r):  # noqa: A002
    o = _now()
    got = _U()
    if _lib().moy_world_nearest(o.w, _handle(a), _text(kind), _units(r), got) != 0:
        _refuse(o)
    return _actor(o, got.value)


def cast(x, y, dx, dy):
    o = _now()
    walled = _B()
    got = _lib().moy_world_cast(o.w, _units(x), _units(y), _units(dx), _units(dy), walled)
    return "wall" if walled.value else _actor(o, got)


def solid(x, y, skip=None, /):
    o = _now()
    who = _U()
    one = type(skip) is Actor
    got = _lib().moy_world_solid(o.w, _units(x), _units(y), skip._h if one else 0,
                                 None if one or skip is None else _text(skip), who)
    if got < 0:
        _refuse(o)
    return _actor(o, who.value) or ("wall" if got else None)


def top(x, y, /):
    at = _I32()
    return _number(at.value / 256) if _lib().moy_world_roof(_now().w, _units(x), _units(y), at) else None


def on_floor(a):
    return _lib().moy_world_on_floor(_now().w, _handle(a))


def _walked(o, k):
    while True:
        a = _actor(o, _lib().moy_world_walk_next(_now().w, k))
        if a is None:
            return
        yield a


def each(kind):  # noqa: A002
    o = _now()
    k = _Walk()
    if _lib().moy_world_walk(o.w, k, _text(kind)) != 0:
        _refuse(o)
    return _walked(o, k)


def within(a, kind, r):  # noqa: A002
    o = _now()
    k = _Walk()
    if _lib().moy_world_walk_within(o.w, k, _handle(a), _units(r), _text(kind)) != 0:
        _refuse(o)
    return _walked(o, k)


def on(who, event, filter):  # noqa: A002
    o = _now()
    h = _lib().moy_world_on(o.w, None if who is o.stage else _text(who), _text(event),
                            None if filter is None else _text(filter))
    if h < 0:
        _refuse(o)
    return h


def send(name):
    o = _now()
    if _lib().moy_world_send(o.w, _text(name)) != 0:
        _refuse(o)


def _timer(a, secs, name, every):
    o = _now()
    stage = a is o.stage
    if _lib().moy_world_timer(o.w, 0 if stage else _handle(a), stage, secs, _text(name), every) != 0:
        _refuse(o)


def after(a, secs, name):
    _timer(a, secs, name, False)


def every(a, secs, name):
    _timer(a, secs, name, True)


def pause(on=True):
    _lib().moy_world_pause(_now().w, bool(on))


def step():
    _lib().moy_world_step_once(_now().w)


def begin(o, rate):
    use(o)
    _lib().moy_world_begin(_now().w, rate)


def press(p, mask):
    _lib().moy_world_press(_now().w, p, mask)


def button(name):
    return _lib().moy_world_button(_text(name))


def level(cells, w, h, flags):
    o = _now()
    if flags is not None and (min(w, h) < 0 or len(flags) < 512 or (cells is not None and len(cells) < w * h)):
        raise ValueError("the level is short")
    o.level = at = [None if b is None else (ctypes.c_char * len(b)).from_buffer(b) for b in (cells, flags)]
    _lib().moy_world_level(o.w, at[0], w, h, at[1])


def run(fns, say):
    o = _now()
    d = _lib()
    if d.moy_world_step(o.w) < 0:
        _refuse(o)
    call = _Call()
    while o.w is not None and d.moy_world_next(o.w, call):
        fn = fns[call.handler]
        a = getattr(call, "self")
        args = [_actor(o, a) if a else o.stage]
        if call.other:
            args.append(_actor(o, call.other))
        elif call.event == _PRESS:
            args.append(call.player)
        elif call.side:
            args.append(call.side.decode())
        if say is not None:
            line = ctypes.create_string_buffer(120)
            d.moy_world_line(o.w, call, line, 120)
            say(line.value.decode(), call.handler)
        fn(*args)
    return stats(o)[3] if o.w is not None else 0


def rows(q, first):
    o = _now()
    if first:
        o.at = _Draw()
    scale = _I()
    at, n = q.buffer_info()
    got = _lib().moy_world_draw(o.w, o.at, at + 8, n // 4 - 1, scale)
    q[0] = 4 + 4 * max(got, 0)
    return scale.value if got > 0 else got


def look(out, sheet, pix):
    o = _now()
    was = _Draw.from_buffer_copy(o.at)
    k, w, h = _Look(), _I(), _I()
    _lib().moy_world_look(o.w, o.at, k)
    if k.say:
        out[0], out[1] = k.x, k.y
        return k.say.decode()
    more = _lib().moy_world_turned(k, (ctypes.c_char * len(sheet)).from_buffer(sheet),
                                   (ctypes.c_char * len(pix)).from_buffer(pix), len(pix), w, h)
    if more:
        o.at = was
        return more
    w, h, n = w.value, h.value, k.scale
    out[0], out[1], out[2], out[3], out[4] = k.x - w * n // 2, k.y - h * n // 2, w, h, n
    return None


def box(slot, out):
    b = (_I * 4)()
    label = ctypes.create_string_buffer(40)
    if not _lib().moy_world_box(_now().w, slot, b, label, 40):
        return None
    for i in range(4):
        out[i] = b[i]
    return label.value.decode()


def digest(o):
    d = _lib()
    h = d.moy_world_digest(o.w)
    for s in range(d.moy_world_top(o.w)):
        if d.moy_world_at(o.w, s):
            for i, (n, _first) in enumerate(o.own.get(d.moy_world_slot_kind(o.w, s), ())):
                h += d.moy_world_mix(s, n.encode(), _value(o.col[i][s]))
    return h & 0xFFFFFFFF


def stats(o):
    d = _lib()
    s = _Stats()
    d.moy_world_stats(o.w, s)
    return (s.ticks, s.delivered, s.unheard, s.dropped, s.live, d.moy_world_top(o.w), d.moy_world_bytes(o.w))
