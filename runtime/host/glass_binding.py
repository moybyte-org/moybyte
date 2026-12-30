# Map (grep -n a name to jump there):
#   Buf                          a BUF row and its view (buf() makes one)
#   owner                        an OWNER row: a lifetime that holds loans
#   Canvas                       a CANVAS row: pixels, draw state, colour table
#   kernel_epoch                 the kernel's own-draw counter the frame gate reads
#   DsiCompositor                the Waveshare's present, over a dsi and a ppa
#   RotatedCompositor            the Guition P4's rotated present
#   rotate_rect                  a landscape rect -> the portrait rect it lands on
"""The glass (native/moy_glass) on CPython, by ctypes: the module `moy_glass`
as the boards and the browser import it, name for name, over the same C built
for the host (`moy_glass_host.c` holds its allocators).

`host_canvas.install()` puts this module where `import moy_glass` finds it.
What it adds to the C is what ctypes cannot do by itself: a Buf's and a
Canvas's lifetime ends with the Python object (`__del__`, which CPython runs
the moment the last reference goes), and a view of C memory is a plain
writable memoryview made by `PyMemoryView_FromMemory`, so the rest of the host
sees the same buffer type a board's moy_alloc view is. When a Buf's row goes --
release(), its owner's end or reclaim, or the Buf's collection -- its view is
released in that same call, so a canvas still holding it raises on its next
draw instead of writing pixels the pool has lent again (the board's binding
neuters it to nothing). A slice or cast of the view is a view of its own and
is not released: nothing keeps one.
"""

from __future__ import annotations

import ctypes
import os
import weakref

from . import host_native, native_build
from moy_glass_face import (
    moy_dsi_ops_t as _DsiOps, moy_dsi_t as _Dsi, moy_glass_stats_t as _Stats,
    moy_rect_t as _Rect, moy_rot_ops_t as _RotOps, moy_rot_t as _Rot)

_HERE = os.path.dirname(os.path.abspath(__file__))
_GLASS = os.path.join(native_build.ROOT, "native", "moy_glass")
_KERNEL = os.path.join(native_build.ROOT, "native", "moy_kernel")
_SPINE = os.path.join(native_build.ROOT, "native", "moy_spine")
# The toolkit (native/moy_ui) is compiled into this library: its primitives
# draw into the canvas rows this library holds (runtime/host/moy_ui_binding.py).
_UI = os.path.join(native_build.ROOT, "native", "moy_ui")
_GFX = os.path.join(native_build.ROOT, "native", "moy_gfx")
_SHIM = os.path.join(_GLASS, "moy_glass_host.c")
_CACHE = os.path.join(native_build.ROOT, ".build", "host_glass")   # an edited style's
_SOURCES = ("moy_buf.h", "moy_canvas.h", "moy_present.h", "moy_screen_slot.h",
            "moy_glass.c", "moy_present_banded.c", "moy_present_dsi.c", "moy_present_rot.c", "moy_present_game.c", "moy_ring.h", "moy_cursor.h", "moy_cursor.c", "moy_htab.h", "moy_htab.c",
            "moy_ui.h", "moy_ui.c", "moy_ui_glyph.c", "moy_ui_draw.c", "moy_ui_paint.c", "moy_ui_depth.c", "moy_ui_parts.c",
            "moy_ui_interact.c", "moy_ui_api.h", "moy_ui_over_keys.h", "moy_ui_api_int.h", "moy_ui_api.c", "moy_ui_api_text.c",
            "moy_ui_api_kept.c", "moy_ui_api_pan.c", "moy_ui_api_table.c", "moy_ui_api_pop.c", "moy_ui_api_host.c",
            "moy_ui_text.h", "moy_ui_icon_paths.h", "moy_ui_faces.h", "moy_ui_text.c",
            "moy_ui_sink.c", "moy_theme.h", "moy_theme.c", "moy_json.h", "moy_json.c",
            "moy_ui_tables.h",
            "moy_ui_tables.c", "moy_str.h", "moy_str.c", "moy_str_table.h", "moy_str_table.c",
            # ...and the text path and the raster under it, as gfx_binding
            # builds them (libmoy at RGB565: the flag is in build() below)
            "moy_text.h", "moy_text.c", "moy_gfx_kernels.h", "moy_gfx_kernels.c",
            "moy_gfx_base.h", "moy_gfx_base.c",
            "moy_shape.h", "moy_shape.c", "moy_path.h", "moy_path.c", "moy_path_faces.h",
            "moy.h", "moy_pixel.h", "moy_canvas.c", "moy_sprite.c", "moy_data.c")

ROLE_LAYER, ROLE_BAKE, ROLE_SCRATCH, ROLE_CACHE, ROLE_PAINT, ROLE_POOL = range(1, 7)
ORIGIN_HEAP, ORIGIN_POOL, ORIGIN_ALLOC = 0, 1, 2
CLASS_KERNEL, CLASS_CART = 0, 1
ROWS = 256
ST_LEN = 16
POOL_BYTES = 4 * 1024 * 1024
OK, STALE, FULL, NOMEM, BAD = range(5)

_U32 = ctypes.c_uint32
_I = ctypes.c_int
_P = ctypes.c_void_p
_Z = ctypes.c_size_t
_PU32 = ctypes.POINTER(ctypes.c_uint32)


_SIGS = (
    ("moy_glass_host_init", [_U32], _I),
    ("moy_glass_host_live_bytes", [], _Z),
    ("moy_glass_host_px", [_U32], _P),
    ("moy_glass_host_row", [_U32, _PU32], _I),
    ("moy_glass_host_canvas_row", [_U32], _P),
    ("moy_glass_host_canvas_state_offset", [], _Z),
    ("moy_glass_host_canvas_pal_offset", [], _Z),
    ("moy_glass_set_pool_bound", [_U32], None),
    ("moy_glass_evict", [], None),
    ("moy_glass_stats", [ctypes.POINTER(_Stats)], None),
    ("moy_buf_new", [_PU32, _Z, ctypes.c_uint8, _U32], _I),
    ("moy_buf_heap", [_PU32, _Z, ctypes.c_uint8, _U32], _I),
    ("moy_buf_cache", [_PU32, _Z, ctypes.c_uint8, ctypes.c_uint8], _I),
    ("moy_buf_keep", [_U32, _I], _I),
    ("moy_glass_on_gone", [ctypes.c_void_p], None),
    ("moy_buf_set_holder", [_U32, _U32], _I),
    ("moy_buf_release", [_U32], _I),
    ("moy_buf_slots", [], _U32),
    ("moy_buf_at", [_U32], _U32),
    ("moy_owner_new", [_PU32, ctypes.c_char_p, ctypes.c_uint8], _I),
    ("moy_owner_reclaim", [_U32, _U32], _I),
    ("moy_owner_end", [_U32], _I),
    ("moy_canvas_new", [_PU32, ctypes.c_uint16, ctypes.c_uint16, _U32, _U32], _I),
    ("moy_canvas_point", [_U32, _P, _U32, _U32], _I),
    ("moy_canvas_release", [_U32], _I),
    ("moy_canvas_count", [], _U32),
    ("moy_glass_kernel_epoch", [], _U32),
    ("moy_glass_kernel_bump", [], None),
    ("moy_canvas_block", [_P], None),
    ("moy_canvas_cart", [_I], None),
    ("moy_canvas_block_words", [], _P),
)

_LIB = [None]

_FROM_MEMORY = ctypes.pythonapi.PyMemoryView_FromMemory
_FROM_MEMORY.argtypes = [ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_int]
_FROM_MEMORY.restype = ctypes.py_object
_PyBUF_WRITE = 0x200


def _part(ui_dir=None):
    return native_build.Part("glass", _SOURCES, (_GLASS, _SPINE, ui_dir or _UI, _GFX,
                                                  native_build.LIBMOY, _KERNEL), shim=_SHIM)


# This module's share of the host's one library (runtime/host/host_native.py).
PART = _part()


def build(verbose=False, ui_dir=None, cache=None):
    """The library's path: the host's one (runtime/host/host_native.py). `ui_dir`
    builds the glass ALONE over another copy of native/moy_ui
    (tests/test_ui_tables.py's edited style), into `cache`: a library of the
    test's own, which the console never loads."""
    if ui_dir is None:
        return host_native.build(verbose)
    import moy_mem
    return native_build.build_parts("moy_glass", [_part(ui_dir), moy_mem.PART], cache or _CACHE,
                                    cflags=native_build.BASE_CFLAGS + ["-DMOY_PIXEL_RGB565=1"],
                                    verbose=verbose)


def _lib():
    if _LIB[0] is None:
        path = build()
        if path is None:
            raise ImportError("moy_glass: no C compiler for the host build")
        d = native_build.load_cdll(path, _SIGS)
        if d.moy_glass_host_init(POOL_BYTES) != OK:
            raise MemoryError("glass: no tables")
        d.moy_glass_on_gone(ctypes.cast(_ON_GONE, ctypes.c_void_p))
        _LIB[0] = d
    return _LIB[0]


def _view(addr, n):
    return _FROM_MEMORY(addr, n, _PyBUF_WRITE)


def _raise(rc, what):
    if rc == STALE:
        raise ValueError("stale %s handle" % what)
    if rc == FULL:
        raise MemoryError("the glass's %s table is full" % what)
    if rc == BAD:
        raise ValueError("glass: bad argument")
    raise MemoryError


def _collect():
    import gc
    gc.collect()


# The Buf holding each live BUF row, by handle, so an owner's end or reclaim
# releases the views of the rows it returned (_sweep_bufs), and the ledger's
# drop of a cache row releases its view in that same call (_on_gone).
_HELD = {}


def _dropped(h):
    ref = _HELD.get(h)
    b = ref() if ref is not None else None
    if b is not None and b.h == h:
        try:
            b._gone()
        except BufferError as exc:          # something holds the bytes: loud
            print("moy_glass: a dropped cache's view is still exported:", exc)


_ON_GONE = ctypes.CFUNCTYPE(None, ctypes.c_uint32)(_dropped)


class Buf:
    """A BUF row and its bytes; `view` is their writable memoryview."""

    __slots__ = ("h", "view", "_heap", "_cv", "__weakref__")

    def __init__(self, h, view, heap=None):
        self.h = h
        self.view = view
        self._heap = heap
        self._cv = None
        _HELD[h] = weakref.ref(self)

    def _gone(self):
        """The row went: the view raises on every use from here on, and the
        canvas drawing into it (`watch`) draws nowhere, as a board's canvas
        does through its neutered view."""
        if _HELD.get(self.h) is not None and _HELD[self.h]() is self:
            del _HELD[self.h]
        self.h = 0
        self._heap = None
        cv = self._cv() if self._cv is not None else None
        self._cv = None
        if cv is not None:
            cv.release()
        self.view.release()

    def _row(self):
        if not self.h:
            return None
        out = (ctypes.c_uint32 * 6)()
        if _lib().moy_glass_host_row(self.h, out) != OK:
            self._gone()
            return None
        return out

    @property
    def live(self):
        return self._row() is not None

    @property
    def nbytes(self):
        r = self._row()
        return r[0] if r is not None else 0

    @property
    def role(self):
        r = self._row()
        return r[1] if r is not None else -1

    @property
    def origin(self):
        r = self._row()
        return r[2] if r is not None else -1

    def release(self):
        h = self.h
        if h:
            lib = _LIB[0]
            if lib:
                lib.moy_buf_release(h)
        self._gone()

    def _hold_by(self, d):
        if self.h:
            p = _lib().moy_glass_host_px(self.h)
            if p:
                import moy_mem
                (moy_mem.hold if d > 0 else moy_mem.unhold)(p)
        return self

    def hold(self):
        """Keep this cache from the ledger's drops until unhold(); `with
        buf.hold():` holds for the block."""
        return self._hold_by(1)

    def unhold(self):
        self._hold_by(-1)

    def __enter__(self):
        return self

    def __exit__(self, typ, val, tb):         # named, not *exc: a tuple a frame would allocate
        self._hold_by(-1)

    def keep(self, order):
        """This buffer made a ledger cache of `order` where it stands, or
        (-1) a required buffer again: False where the row went."""
        return bool(self.h) and self._row() is not None \
            and _lib().moy_buf_keep(self.h, int(order)) == OK

    def __del__(self):
        try:
            self.release()
        except Exception:  # noqa: BLE001 -- interpreter teardown
            pass


def _sweep_bufs():
    """After an owner's end or reclaim: every Buf whose row went is released
    now, not the next time something asks it."""
    out = (ctypes.c_uint32 * 6)()
    lib = _lib()
    held = None
    while True:
        try:
            rows = list(_HELD.items())
            break
        except RuntimeError:        # a collection during the copy freed a Buf
            continue
    for h, ref in rows:
        if lib.moy_glass_host_row(h, out) != OK:
            b = ref()
            if b is None:
                _HELD.pop(h, None)
                continue
            try:
                b._gone()
            except BufferError as exc:     # something holds the bytes it
                held = exc                 # names: loud, once every row is done
    if held is not None:
        raise held


def buf(nbytes, role, owner=0):
    lib = _lib()
    n = int(nbytes)
    if n <= 0:
        raise ValueError("size must be positive")
    h = ctypes.c_uint32()
    rc = lib.moy_buf_new(ctypes.byref(h), n, int(role), int(owner))
    if rc == FULL:
        _collect()
        rc = lib.moy_buf_new(ctypes.byref(h), n, int(role), int(owner))
    if rc == OK:
        return Buf(h.value, _view(lib.moy_glass_host_px(h.value), n))
    if rc != NOMEM:
        _raise(rc, "buffer")
    ba = bytearray(n)
    rc = lib.moy_buf_heap(ctypes.byref(h), n, int(role), int(owner))
    if rc != OK:
        _raise(rc, "buffer")
    return Buf(h.value, memoryview(ba), ba)


def watch(b, cv):
    """Host only: canvas `cv` draws into Buf `b`'s view, so the row's going
    points it at nothing (DeviceCanvas.release) before the view is released.
    A board's neutered view is that already."""
    b._cv = weakref.ref(cv)


def cache(nbytes, order, role=ROLE_LAYER):
    """A buffer the kernel holds as a ledger cache of `order`: not live, with
    an empty view, where the ledger refuses it for want of headroom."""
    lib = _lib()
    n = int(nbytes)
    if n <= 0 or not 0 <= int(order) < 9:
        raise ValueError("moy_glass.cache: a size of 1 or more and one of moy_mem's drop "
                         "orders")
    h = ctypes.c_uint32()
    rc = lib.moy_buf_cache(ctypes.byref(h), n, int(role), int(order))
    if rc == OK:
        return Buf(h.value, _view(lib.moy_glass_host_px(h.value), n))
    if rc != NOMEM:
        _raise(rc, "buffer")
    b = Buf.__new__(Buf)
    b.h = 0
    b._heap = None
    b._cv = None
    b.view = memoryview(bytearray(0))
    return b


def owner(tag, cls=CLASS_CART):
    h = ctypes.c_uint32()
    rc = _lib().moy_owner_new(ctypes.byref(h), str(tag).encode(), int(cls))
    if rc == FULL:          # a dropped host console's lifetimes end at its collection
        _collect()
        rc = _lib().moy_owner_new(ctypes.byref(h), str(tag).encode(), int(cls))
    if rc != OK:
        _raise(rc, "owner")
    return h.value


def reclaim(h, roles=0):
    rc = _lib().moy_owner_reclaim(int(h), int(roles))
    _sweep_bufs()
    if rc != OK:
        _raise(rc, "owner")


def owner_end(h):
    rc = _lib().moy_owner_end(int(h))
    _sweep_bufs()
    if rc != OK:
        _raise(rc, "owner")


def row(h):
    out = (ctypes.c_uint32 * 6)()
    if _lib().moy_glass_host_row(int(h), out) != OK:
        _raise(STALE, "buffer")
    return tuple(out)


def rows(own=None):
    lib = _lib()
    out = []
    for s in range(lib.moy_buf_slots()):
        h = lib.moy_buf_at(s)
        if not h:
            continue
        r = row(h)
        pooled = r[1] == ROLE_POOL
        if own is None:
            keep = not pooled
        elif own < 0:
            keep = pooled
        else:
            keep = not pooled and r[3] == own
        if keep:
            out.append(h)
    return out


def stats():
    s = _Stats()
    lib = _lib()
    lib.moy_glass_stats(ctypes.byref(s))
    return tuple(getattr(s, n) for n, _ in _Stats._fields_) + (lib.moy_canvas_count(),)


def set_pool_bound(n):
    _lib().moy_glass_set_pool_bound(int(n))


def evict():
    _lib().moy_glass_evict()


def live_bytes():
    """The host's pixel bytes outstanding (tests: every release frees)."""
    return _lib().moy_glass_host_live_bytes()


class Canvas:
    """A CANVAS row: `state` and `pal` view its draw state and colour table."""

    __slots__ = ("h", "state", "pal", "_target", "_arr")

    def __init__(self, w, h, caps=0, own=0):
        lib = _lib()
        ch = ctypes.c_uint32()
        rc = lib.moy_canvas_new(ctypes.byref(ch), int(w), int(h), int(caps), int(own))
        if rc == FULL:
            _collect()
            rc = lib.moy_canvas_new(ctypes.byref(ch), int(w), int(h), int(caps),
                                    int(own))
        if rc != OK:
            _raise(rc, "canvas")
        self.h = ch.value
        base = lib.moy_glass_host_canvas_row(self.h)
        self.state = _view(base + lib.moy_glass_host_canvas_state_offset(),
                           4 * ST_LEN).cast("i")
        self.pal = _view(base + lib.moy_glass_host_canvas_pal_offset(), 128).cast("H")
        self._target = None
        self._arr = None

    def point(self, target, buf_h=0):
        arr = (ctypes.c_char * len(target)).from_buffer(target)
        if _lib().moy_canvas_point(self.h, ctypes.addressof(arr), len(target) // 2,
                                   int(buf_h)) != OK:
            _raise(STALE, "canvas")
        self._target = target
        self._arr = arr

    def release(self):
        h = self.h
        if h:
            self.h = 0
            lib = _LIB[0]
            if lib:
                lib.moy_canvas_release(h)
        self._arr = None
        self._target = None

    def __del__(self):
        try:
            self.release()
        except Exception:  # noqa: BLE001 -- interpreter teardown
            pass


# -- the kernel epoch ---------------------------------------------------------

def kernel_epoch():
    return _lib().moy_glass_kernel_epoch()


def kernel_bump():
    _lib().moy_glass_kernel_bump()


def block(words):
    """The live theme's 64 RGB565 words (wire order) into every canvas row's
    entries 64..127 (native/moy_glass/moy_canvas.h); None clears it."""
    if words is None:
        _lib().moy_canvas_block(None)
        return
    arr = (ctypes.c_uint16 * 64)(*[int(w) & 0xFFFF for w in words])
    _lib().moy_canvas_block(ctypes.cast(arr, ctypes.c_void_p))


def cart(on):
    """The cart boundary's colour mask: 63 while a cart's code runs."""
    _lib().moy_canvas_cart(1 if on else 0)


def block_view():
    """The block's 64 words (wire order) as a view."""
    return _view(_lib().moy_canvas_block_words(), 128).cast("H")


def cmask():
    """A one-byte view of the colour mask the canvas class's verbs read."""
    return _view(ctypes.addressof(ctypes.c_uint8.in_dll(_lib(), "moy_canvas_cmask")), 1)


# -- present: the DSI compositor (native/moy_glass/moy_present.h) ----------------
#
# The same C state machine the boards' moy_glass.DsiCompositor drives, with its
# transport the two modules passed in (a test's moy_dsi and moy_ppa doubles):
# the face below is the MP binding's, name for name.

_ticks_us = None    # a test's clock; None reads time.perf_counter_ns

# overlap_stats()'s fields, in order, on every DSI compositor: the PERF line
# labels both P4s' tuples with them. A slot a path does not have is None.
OVERLAP_FIELDS = ("deferred", "obsolete", "fences", "fence_us",
                  "game_n", "game_us", "timeouts")


def _now_us():
    if _ticks_us is not None:
        return _ticks_us() & 0xFFFFFFFF
    import time
    return (time.perf_counter_ns() // 1000) & 0xFFFFFFFF


_DSI_CB = dict(_DsiOps._fields_)
_SHOW, _VOID, _BOOL = _DSI_CB["show"], _DSI_CB["msync"], _DSI_CB["ppa_done"]
_TICKS, _REFRESHES = _DSI_CB["ticks_us"], _DSI_CB["refreshes"]


def _dsi_lib():
    lib = _lib()
    if not getattr(lib, "_dsi_sigs", False):
        lib.moy_dsi_init.argtypes = [ctypes.POINTER(_Dsi), ctypes.POINTER(_DsiOps),
                                     ctypes.c_int]
        lib.moy_dsi_present.argtypes = [ctypes.POINTER(_Dsi), ctypes.c_bool]
        lib.moy_dsi_present_pending.argtypes = [ctypes.POINTER(_Dsi)]
        lib.moy_dsi_fence.argtypes = [ctypes.POINTER(_Dsi)]
        lib.moy_dsi_show_landed.argtypes = [ctypes.POINTER(_Dsi)]
        lib.moy_dsi_show_game.argtypes = [ctypes.POINTER(_Dsi)]
        lib.moy_dsi_show_game.restype = None
        lib.moy_dsi_last.argtypes = [ctypes.POINTER(_Dsi)]
        lib.moy_dsi_last.restype = ctypes.c_int
        lib.moy_present_copy_rect.argtypes = [_P, _P] + [ctypes.c_int] * 5
        lib.moy_present_copy_rect.restype = None
        for f in (lib.moy_dsi_init, lib.moy_dsi_present, lib.moy_dsi_show_landed,
                  lib.moy_dsi_present_pending, lib.moy_dsi_fence):
            f.restype = None
        lib._dsi_sigs = True
    return lib


def _copy_rect(ppa, dst, src, W, H, x, y, w, h):
    """modmoy_glass_dsi.c's glass_copy: the rect, clipped to W x H, of `src`
    into `dst` -- whole rows through ppa.copy where it takes them, else a
    row copy."""
    if x < 0:
        w, x = w + x, 0
    if y < 0:
        h, y = h + y, 0
    w = min(w, W - x)
    h = min(h, H - y)
    if w <= 0 or h <= 0:
        return
    cp = getattr(ppa, "copy", None) if ppa is not None else None
    if x == 0 and w == W and cp is not None and cp(dst, src, y * W * 2, h * W * 2):
        return
    if len(dst) < W * H * 2 or len(src) < W * H * 2:
        raise ValueError("copy_last buffers")
    da = (ctypes.c_char * len(dst)).from_buffer(dst)
    sa = (ctypes.c_char * len(src)).from_buffer(src)
    _dsi_lib().moy_present_copy_rect(ctypes.addressof(da), ctypes.addressof(sa),
                                     W * 2, x, y, w, h)


def _fbcpy(ppa, dst, dw, dh, src, sw, sh, b, nb):
    """modmoy_glass.c's glass_fbcpy: the transport's 2D-DMA took the block."""
    fb = getattr(ppa, "fbcpy", None) if ppa is not None else None
    return fb is not None and bool(fb(dst, dw, dh, b[0], b[1], src, sw, sh, b[2], b[3],
                                      b[4], b[5], nb))


def _shift_fence(ppa, comp):
    """modmoy_glass.c's glass_shift_fence."""
    if comp._shift_fly:
        comp._shift_fly = False
        w = getattr(ppa, "fbcpy_wait", None)
        if w is not None:
            w()


def _shift(ppa, dst, src, W, H, x, y, w, h, dx, dy, comp):
    """modmoy_glass.c's glass_shift: the block moved (x, y, sx, sy, w, h), or
    None; the 2D-DMA's copy queued sets `comp._shift_fly`."""
    from . import gfx_binding
    if len(dst) < W * H * 2 or len(src) < W * H * 2:
        raise ValueError("shift_last buffers")
    b = gfx_binding.shift_clip(W, H, x, y, w, h, dx, dy)
    if b is None:
        return None
    if dst is not src and _fbcpy(ppa, dst, W, H, src, W, H, b, True):
        comp._shift_fly = True
        return b
    gfx_binding.shift_rect(dst, src, W, x, y, w, h, dx, dy)
    return b


def _copy_into(ppa, src, W, H, buf, stride, x, y, w, h, lx=0, ly=0):
    """modmoy_glass.c's glass_copy_into."""
    from . import gfx_binding
    if stride <= 0 or len(src) < W * H * 2:
        raise ValueError("copy_last_into buffers")
    rows = len(buf) // 2 // stride
    b = gfx_binding.block_clip(stride, rows, W, H, lx, ly, x, y, w, h)
    if b is None:
        return
    if buf is not src and _fbcpy(ppa, buf, stride, rows, src, W, H, b, False):
        return
    gfx_binding.copy_block(buf, stride, src, W, *b)


class DsiCompositor:
    """moy_glass.DsiCompositor on CPython: the backend contract plus the
    deferred present, over `dsi` and `ppa`."""

    def __init__(self, dsi, ppa=None):
        self._dsi = dsi
        self._ppa = ppa
        self._stamp_pending = None
        self._strokes_pending = None
        self._shift_fly = False
        dsi.backlight(False)        # dark until the first composed frame
        dsi.init()
        self._w = dsi.WIDTH
        self._h = dsi.HEIGHT
        try:
            import moy_gfx
            self._gfx = moy_gfx
        except ImportError:
            self._gfx = None
        n = dsi.nfbs() if hasattr(dsi, "nfbs") else 1
        self._fbs = [dsi.fb(i) for i in range(n)] if n > 1 else [dsi.fb()]
        if self._gfx is not None:
            for f in self._fbs:
                self._gfx.fill(f, self._w * self._h, 0)

        def show(_ctx, i):
            dsi.show(i)

        def msync(_ctx):
            dsi.flush()

        def ppa_sync(_ctx):
            if ppa is not None:
                ppa.sync()
                ts = getattr(ppa, "table_sync", None)
                if ts is not None:
                    ts()

        def ppa_done(_ctx):
            for verb in ("done", "table_done"):
                done = getattr(ppa, verb, None) if ppa is not None else None
                if done is not None and not done():
                    return False
            return True

        def refreshes(_ctx):
            return dsi.refreshes()

        snap_wait = getattr(ppa, "snap_wait", None) if ppa is not None else None

        self._cb = (_SHOW(show), _VOID(msync), _VOID(ppa_sync), _BOOL(ppa_done),
                    _VOID(lambda _ctx: snap_wait()) if snap_wait is not None
                    else _VOID(),
                    _TICKS(lambda _ctx: _now_us()),
                    _REFRESHES(refreshes) if hasattr(dsi, "refreshes")
                    else _REFRESHES())
        self._ops = _DsiOps(*self._cb)
        self._d = _Dsi()
        _dsi_lib().moy_dsi_init(ctypes.byref(self._d), ctypes.byref(self._ops), n)

    @property
    def _composite_pending(self):
        return self._d.composite_pending

    @_composite_pending.setter
    def _composite_pending(self, on):
        self._d.composite_pending = bool(on)

    @property
    def _back(self):
        return self._d.back

    @property
    def _pending(self):
        return None if self._d.pending < 0 else self._d.pending

    @property
    def _last(self):
        return None if self._d.last < 0 else self._d.last

    @property
    def _pend3(self):
        d = self._d
        return [(d.pend[i], "stamp" if d.kind[i] else "game") for i in range(d.npend)]

    @property
    def _busy3(self):
        d = self._d
        return [d.busy[i] for i in range(d.nbusy)]

    def size(self):
        return (self._w, self._h)

    def framebuffer(self):
        return self._fbs[self._d.back]

    back_buffer = framebuffer

    def gfx(self):
        return self._gfx

    def flush(self):
        kicked = False
        _shift_fence(self._ppa, self)
        _dsi_lib().moy_dsi_show_landed(ctypes.byref(self._d))
        st = self._stamp_pending
        if st is not None:
            self._stamp_pending = None
            try:
                a = tuple(st[:8]) + (1,)
                if len(st) >= 12:       # the block of the layer on the glass
                    a = (a[:3] + (st[3] + st[8], st[4] + st[9]) + a[5:]
                         + tuple(st[8:12]))
                b = tuple(a[9:13]) if len(a) > 9 else (0, 0, a[6], a[7])
                fb = getattr(self._ppa, "fbcpy", None)
                if fb is None or not fb(*(a[:8] + b + (True,))):
                    self._ppa.blit_async(*a)
                kicked = True
            except Exception:  # noqa: BLE001 -- refusal -> draw it on the CPU
                print("Moybyte P4 stamp kick failed -> CPU")
                if self._gfx is not None:
                    try:
                        self._gfx.blit565(*(tuple(st[:8]) + (-1,)))
                    except Exception:  # noqa: BLE001 -- worst case: one stale frame
                        pass
        st = self._strokes_pending
        if st is not None:
            self._strokes_pending = None
            if self._ppa is not None and self._ppa.strokes(*st):
                kicked = True
            else:
                print("Moybyte P4 strokes refused -> CPU")
                ts = getattr(self._ppa, "table_sync", None)
                if ts is not None:
                    ts()
                if self._gfx is not None:
                    self._gfx.strokes(*st)
        _dsi_lib().moy_dsi_present(ctypes.byref(self._d), kicked)

    def present_pending(self):
        _dsi_lib().moy_dsi_present_pending(ctypes.byref(self._d))

    # A LATE GAME SHOW (moy_present.h): the queued game frame was composited
    # from the compositor's own copy.
    @property
    def _game_late(self):
        return self._d.game_late

    @_game_late.setter
    def _game_late(self, on):
        self._d.game_late = bool(on)

    def show_game(self):
        _dsi_lib().moy_dsi_show_game(ctypes.byref(self._d))

    def copy_last(self, x, y, w, h):
        _shift_fence(self._ppa, self)
        last = _dsi_lib().moy_dsi_last(ctypes.byref(self._d))
        if last < 0:
            return False
        if last != self._d.back:
            _copy_rect(self._ppa, self._fbs[self._d.back], self._fbs[last],
                       self._w, self._h, x, y, w, h)
        return True

    def shift_last(self, x, y, w, h, dx, dy):
        _shift_fence(self._ppa, self)
        last = _dsi_lib().moy_dsi_last(ctypes.byref(self._d))
        if last < 0:
            return False
        _shift(self._ppa, self._fbs[self._d.back], self._fbs[last], self._w, self._h,
               x, y, w, h, dx, dy, self)
        return True

    def shift_fence(self):
        _shift_fence(self._ppa, self)

    def copy_last_into(self, buf, stride, x, y, w, h, lx=0, ly=0):
        _shift_fence(self._ppa, self)
        last = _dsi_lib().moy_dsi_last(ctypes.byref(self._d))
        if last < 0:
            return False
        _copy_into(self._ppa, self._fbs[last], self._w, self._h, buf, stride, x, y, w, h,
                   lx, ly)
        return True

    def sync(self):
        _shift_fence(self._ppa, self)
        _dsi_lib().moy_dsi_fence(ctypes.byref(self._d))

    def snap_fence(self):
        self._ppa.snap_wait()

    def frame_fence(self):
        _shift_fence(self._ppa, self)
        self._ppa.snap_wait()
        self._ppa.sync()

    def overlap_stats(self):
        try:
            timeouts = self._ppa.stats()[2]
        except Exception:  # noqa: BLE001 -- no PPA
            timeouts = 0
        d = self._d
        return (d.deferred, d.obsolete, d.fences, d.fence_us, d.game_n,
                d.game_us, timeouts)

    def underruns(self):
        try:
            return self._dsi.underruns()
        except Exception:  # noqa: BLE001
            return None

    def set_backlight(self, on=True):
        self._dsi.backlight(bool(on))


# -- present: the rotated DSI compositor (native/moy_glass/moy_present.h) --------

def _game_lib():
    lib = _lib()
    if not getattr(lib, "_game_sigs", False):
        lib.moy_game_composite.argtypes = ([_P, _Z, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                            ctypes.c_int, _P, _Z] + [ctypes.c_int] * 3
                                           + [ctypes.c_bool] * 2)
        lib.moy_game_composite.restype = ctypes.c_int
        lib.moy_game_direct.argtypes = [ctypes.c_int] * 7
        lib.moy_game_direct.restype = ctypes.c_bool
        lib.moy_game_crisp.argtypes = [ctypes.c_bool]
        lib.moy_game_crisp.restype = None
        lib._game_sigs = True
    return lib


def game_composite(dst, dw, dh, dx, dy, src, sw, sh, scale, defer):
    """moy_glass.game_composite: the game composite (moy_present_game.c) of
    `src` into `dst`. 0 done, 1 a PPA op in flight, -1 the PPA demoted; the
    host has no PPA, so the CPU kernel's nearest scale and 0."""
    da = (ctypes.c_char * len(dst)).from_buffer(dst)
    sa = (ctypes.c_char * len(src)).from_buffer(src)
    return _game_lib().moy_game_composite(ctypes.addressof(da), len(dst) // 2, dw, dh,
                                          dx, dy, ctypes.addressof(sa), len(src) // 2,
                                          sw, sh, int(scale * 16), bool(defer), False)


def game_crisp(on):
    """moy_glass.game_crisp: Settings' Game picture, Sharp, for every game composite."""
    _game_lib().moy_game_crisp(bool(on))


_I32 = ctypes.c_int32
_ROT_CB = dict(_RotOps._fields_)
_ROT_SHOW, _ROT_REFRESH, _ROT_WAIT = _ROT_CB["show"], _ROT_CB["refreshes"], _ROT_CB["ppa_wait"]
_ROT_ROTATE, _ROT_SCALE = _ROT_CB["rotate"], _ROT_CB["rotate_scale"]
_ROT_BOUNCE, _ROT_SCRATCH = _ROT_CB["bounce"], _ROT_CB["scratch"]
_ROT_COPY_SCALE = _ROT_CB["copy_scale"]


_ROT_METERS = ("vsync_waits", "full_n", "full_us", "rect_n", "rect_us", "copies",
               "grown", "dmg_n", "dmg_rects", "dmg_declined", "bounced", "stamp_n",
               "refused", "def_n", "pres_n", "late_n", "fences", "fence_us",
               "wait_n", "wait_us", "strip_n", "strip_covered", "copied")


def _rot_lib():
    lib = _lib()
    if not getattr(lib, "_rot_sigs", False):
        R = ctypes.POINTER(_Rot)
        for name, args in (("moy_rot_init", [R, ctypes.POINTER(_RotOps), ctypes.c_int,
                                              ctypes.c_int, ctypes.c_int, ctypes.c_bool,
                                              ctypes.c_bool]),
                           ("moy_rot_set_angle", [R, ctypes.c_int]),
                           ("moy_rot_note_damage", [R] + [ctypes.c_int] * 4),
                           ("moy_rot_paint_game", [R]),
                           ("moy_rot_next_game", [R] + [ctypes.c_int] * 5),
                           ("moy_rot_note_beside", [R] + [ctypes.c_int] * 4),
                           ("moy_rot_strip_moved", [R] + [ctypes.c_int] * 4),
                           ("moy_rot_set_strips", [R, ctypes.POINTER(_Rect), ctypes.c_int]),
                           ("moy_rot_flush", [R]), ("moy_rot_present_pending", [R]),
                           ("moy_rot_fence", [R]), ("moy_rot_last", [R])):
            f = getattr(lib, name)
            f.argtypes = args
            f.restype = None
        lib.moy_rot_on_glass.argtypes = [R]
        lib.moy_rot_on_glass.restype = ctypes.c_int
        lib.moy_rot_last.restype = ctypes.c_int
        lib.moy_rot_full_px.argtypes = [R]
        lib.moy_rot_full_px.restype = ctypes.c_long
        for name in ("moy_rot_rect", "moy_unrot_rect"):
            f = getattr(lib, name)
            f.argtypes = [ctypes.c_int] * 7
            f.restype = _Rect
        lib._rot_sigs = True
    return lib


def rotate_rect(x, y, w, h, angle, lw, lh):
    if angle not in (90, 270):
        raise ValueError("angle 90 or 270")
    r = _rot_lib().moy_rot_rect(x, y, w, h, angle, lw, lh)
    return (r.x, r.y, r.w, r.h)


def unrotate_rect(px, py, pw, ph, angle, lw, lh):
    if angle not in (90, 270):
        raise ValueError("angle 90 or 270")
    r = _rot_lib().moy_unrot_rect(px, py, pw, ph, angle, lw, lh)
    return (r.x, r.y, r.w, r.h)


class RotatedCompositor:
    """moy_glass.RotatedCompositor on CPython: the landscape desk over a
    portrait `dsi`, rotated on `ppa`."""

    retained_frames = 2
    rotated = True
    STALE_LIMIT = 6         # more distinct stale rects than this: a full rotate

    def __init__(self, dsi, ppa, angle=90):
        rotate_rect(0, 0, 1, 1, angle, 2, 2)
        dsi.backlight(False)
        dsi.init()
        if not ppa.init():
            raise OSError("moy_ppa init failed: a portrait panel needs the rotate")
        self._dsi = dsi
        self._ppa = ppa
        self._shift_fly = False
        self.shifts = self.shift_refused = 0
        self._pw = dsi.WIDTH
        self._ph = dsi.HEIGHT
        self._w = self._ph
        self._h = self._pw
        try:
            import moy_gfx
            self._gfx = moy_gfx
        except ImportError:
            self._gfx = None
        self._fbs = [dsi.fb(0), dsi.fb(1), dsi.fb(2)]
        self._held = [buf(self._w * self._h * 2, ROLE_PAINT) for _ in range(2)]
        self._paints = [b.view for b in self._held]
        if self._gfx is not None:
            for f in self._fbs:
                self._gfx.fill(f, self._pw * self._ph, 0)
            for f in self._paints:
                self._gfx.fill(f, self._w * self._h, 0)
        self._scratch_buf = self._scratch = None
        self._scratch_n = 0
        self._game = None
        self._stamp = None
        self._composite_pending = False   # the Waveshare's flag; inert here
        bufs = self._bufs

        def rotate(_c, nb, wb, dst, dw, dh, dx, dy, src, sw, sh, sx, sy, w, h, angle):
            try:
                ppa.rotate(bufs(dst), dw, dh, dx, dy, bufs(src), sw, sh, sx, sy, w, h,
                           angle, nb, wb)
            except OSError:
                if not nb:
                    raise
                return -1
            return 0

        def rotate_scale(_c, nb, wb, dst, dw, dh, dx, dy, src, sw, sh, scale, angle,
                         blk):
            extra = (blk[0], blk[1], blk[2], blk[3]) if blk else ()
            try:
                ppa.rotate_scale(bufs(dst), dw, dh, dx, dy, bufs(src), sw, sh, scale,
                                 angle, nb, wb, *extra)
            except OSError:
                if not nb:
                    raise
                return -1
            return 0

        def bounce(_c, fb, pw, ph, fx, fy, paint, w, h, sx, sy, bw, bh, angle, nb):
            return ppa.rotate_bounce(bufs(fb), pw, ph, fx, fy, bufs(paint), w, h, sx,
                                     sy, bw, bh, angle, nb)

        def copy_scale(_c, fb, pw, ph, px, py, sw, sh, scale, angle):
            return ppa.copy_scale(bufs(fb), pw, ph, px, py, bufs(MOY_ROT_SCRATCH),
                                  bufs(MOY_ROT_GAME), sw, sh, scale, angle)

        def refreshes(_c):
            return dsi.refreshes()

        def scratch(_c, n):
            if self._scratch is None or self._scratch_n < n:
                if self._scratch_buf is not None:   # inside the flush: the queue waited out
                    ppa.sync()
                    self._scratch_buf.release()
                self._scratch_buf = buf(n, ROLE_PAINT)
                self._scratch = self._scratch_buf.view
                self._scratch_n = n

        rb = getattr(ppa, "rotate_bounce", None)
        cs = getattr(ppa, "copy_scale", None)
        self._cb = dict(
            show=_ROT_SHOW(lambda _c, n: dsi.show(n)),
            refreshes=(_ROT_REFRESH(refreshes) if hasattr(dsi, "refreshes")
                       else ctypes.cast(None, _ROT_REFRESH)),
            ppa_sync=_VOID(lambda _c: ppa.sync()),
            ppa_done=_BOOL(lambda _c: bool(ppa.done())),
            ppa_wait=_ROT_WAIT(lambda _c, k: ppa.wait(k)),
            snap_wait=_VOID(lambda _c: ppa.snap_wait()),
            rotate=_ROT_ROTATE(rotate), rotate_scale=_ROT_SCALE(rotate_scale),
            bounce=(_ROT_BOUNCE(bounce) if rb is not None
                    else ctypes.cast(None, _ROT_BOUNCE)),
            copy_scale=(_ROT_COPY_SCALE(copy_scale) if cs is not None
                        else ctypes.cast(None, _ROT_COPY_SCALE)),
            paint=_VOID(lambda _c: self._game[0]()),
            quiet=_BOOL(lambda _c: bool(self._game[1]())),
            scratch=_ROT_SCRATCH(scratch),
            ticks_us=_TICKS(lambda _c: _now_us()))
        self._ops = _RotOps(**self._cb)
        self._r = _Rot()
        _rot_lib().moy_rot_init(ctypes.byref(self._r), ctypes.byref(self._ops),
                                self._pw, self._ph, angle, hasattr(ppa, "wait"),
                                rb is not None)

    def _bufs(self, i):
        if i < 3:
            return self._fbs[i]
        if i < 5:
            return self._paints[i - 3]
        if i == MOY_ROT_SCRATCH:
            return self._scratch
        if i == MOY_ROT_GAME:
            return self._game[2]
        if i == MOY_ROT_PIC:
            return self._game[3]
        return self._stamp[0 if i == MOY_ROT_STAMP_DST else 1]

    # -- the contract -------------------------------------------------------
    def size(self):
        return (self._w, self._h)

    def framebuffer(self):
        return self._paints[self._r.pi]

    back_buffer = framebuffer

    def gfx(self):
        return self._gfx

    @property
    def angle(self):
        return self._r.angle

    @property
    def BOUNCE_MIN_PX(self):
        return self._r.bounce_min_px

    @BOUNCE_MIN_PX.setter
    def BOUNCE_MIN_PX(self, n):
        self._r.bounce_min_px = int(n)

    def set_strips(self, rects):
        rs = (_Rect * max(1, len(rects)))(*[_Rect(*map(int, r)) for r in rects])
        _rot_lib().moy_rot_set_strips(ctypes.byref(self._r), rs, len(rects))

    def strip_moved(self, x, y, w, h):
        _rot_lib().moy_rot_strip_moved(ctypes.byref(self._r), int(x), int(y), int(w),
                                       int(h))

    def strips(self):
        r = self._r
        return [(s.x, s.y, s.w, s.h) for s in r.strips[:r.nstrips]]

    @property
    def _strip_moved(self):
        return self._r.strip_moved

    def set_angle(self, angle):
        rotate_rect(0, 0, 1, 1, angle, self._w, self._h)
        _rot_lib().moy_rot_set_angle(ctypes.byref(self._r), angle)

    def mark_game(self, src, sw, sh, ox, oy, scale, paint, quiet, direct, frame=None):
        place = (int(sw), int(sh), int(ox), int(oy), int(scale * 16))
        _rot_lib().moy_rot_next_game(ctypes.byref(self._r), *place)
        g = self._r.game
        if paint is None:
            direct = _game_lib().moy_game_direct(self._w, self._h, place[2], place[3],
                                                 place[0], place[1], place[4])
            paint = self._paint_game
        _rot_lib().moy_rot_place(ctypes.byref(self._r), *place, bool(direct))
        g.frame = frame is not None
        pic = None
        if frame is not None:
            bx, by, bw, bh, pic, rows, pr, npatch = frame
            g.bx, g.by, g.bw, g.bh, g.rows = bx, by, bw, bh, rows
            g.npatch = min(int(npatch), 4)
            for k in range(6 * g.npatch):
                g.patches[k] = pr[k]
        self._game = (paint, quiet, src, pic)
        self._r.has_game = True

    def _paint_game(self):
        """modmoy_glass_rot.c's rot_paint: the game canvas's composite into
        the paint buffer."""
        g = self._r.game
        game_composite(self._paints[self._r.pi], self._w, self._h, g.ox, g.oy,
                       self._game[2], g.sw, g.sh, g.sx / 16 if g.sx else g.scale, False)

    @property
    def _stamp_pending(self):
        return self._stamp_tuple if self._r.has_stamp else None

    @_stamp_pending.setter
    def _stamp_pending(self, st):
        if st is None:
            self._r.has_stamp = False
            return
        dst, dw, dh, x, y, src, sw, sh = st
        self._stamp_tuple = st
        self._stamp = (dst, src)
        s = self._r.stamp
        s.dw, s.dh, s.x, s.y, s.sw, s.sh = dw, dh, x, y, sw, sh
        self._r.has_stamp = True

    def disarm_scale_fold(self):
        """The console paints over the game it composited: the marked game
        lands in the paint buffer now (moy_rot_paint_game)."""
        _rot_lib().moy_rot_paint_game(ctypes.byref(self._r))

    def note_damage(self, x, y, w, h):
        _rot_lib().moy_rot_note_damage(ctypes.byref(self._r), int(x), int(y), int(w),
                                       int(h))

    @property
    def full_px(self):
        """The pixels past which a frame's description is declined and the
        frame is rotated whole (moy_rot_full_px)."""
        return _rot_lib().moy_rot_full_px(ctypes.byref(self._r))

    def copy_last(self, x, y, w, h):
        _shift_fence(self._ppa, self)
        last = _rot_lib().moy_rot_last(ctypes.byref(self._r))
        if last < 0:
            return False
        _copy_rect(self._ppa, self._paints[self._r.pi], self._paints[last],
                   self._w, self._h, x, y, w, h)
        return True

    def shift_last(self, x, y, w, h, dx, dy):
        _shift_fence(self._ppa, self)
        if not self._ppa.done():
            self.shift_refused += 1
            return False
        last = _rot_lib().moy_rot_last(ctypes.byref(self._r))
        if last < 0:
            return False
        b = _shift(self._ppa, self._paints[self._r.pi], self._paints[last], self._w,
                   self._h, x, y, w, h, dx, dy, self)
        if b is not None:
            self.note_damage(b[0], b[1], b[4], b[5])
        self.shifts += 1
        return True

    def shift_fence(self):
        _shift_fence(self._ppa, self)

    def shift_stats(self):
        return (self.shifts, self.shift_refused)

    def copy_last_into(self, buf, stride, x, y, w, h, lx=0, ly=0):
        _shift_fence(self._ppa, self)
        last = _rot_lib().moy_rot_last(ctypes.byref(self._r))
        if last < 0:
            return False
        _copy_into(self._ppa, self._paints[last], self._w, self._h, buf, stride, x, y, w,
                   h, lx, ly)
        return True

    def flush(self):
        _shift_fence(self._ppa, self)
        _rot_lib().moy_rot_flush(ctypes.byref(self._r))
        self._game = self._game if self._r.has_game else None

    def present_pending(self):
        _rot_lib().moy_rot_present_pending(ctypes.byref(self._r))

    def sync(self):
        _shift_fence(self._ppa, self)
        _rot_lib().moy_rot_fence(ctypes.byref(self._r))

    def drop_scratch(self):
        """A run's end: the game's copy goes back to the glass, made again at
        the next game frame that needs one (modmoy_glass_rot.c's)."""
        b = self._scratch_buf
        if b is None:
            return
        _rot_lib().moy_rot_fence(ctypes.byref(self._r))
        self._scratch_buf = self._scratch = None
        self._scratch_n = 0
        b.release()

    def snap_fence(self):
        self._ppa.snap_wait()

    def frame_fence(self):
        _shift_fence(self._ppa, self)
        if self._r.has_game and self._r.game.frame:
            self._r.has_game = False
        self._ppa.snap_wait()
        self._ppa.sync()

    # -- meters -----------------------------------------------------------------
    def _m(self, *names):
        return tuple(getattr(self._r, n) for n in names)

    def async_stats(self):
        return self._m("def_n", "pres_n", "late_n", "wait_us", "stamp_n", "refused",
                       "bounced")

    def rotate_stats(self):
        return self._m("full_n", "full_us", "rect_n", "rect_us", "copies", "copied")

    def damage_stats(self):
        return self._m("dmg_n", "dmg_rects", "dmg_declined", "grown")

    def strip_stats(self):
        return self._m("strip_n", "strip_covered")

    def overlap_stats(self):
        try:
            timeouts = self._ppa.stats()[2]
        except Exception:  # noqa: BLE001
            timeouts = 0
        r = self._r
        return (r.def_n, None, r.fences, r.fence_us, r.wait_n, r.wait_us, timeouts)

    def underruns(self):
        try:
            return self._dsi.underruns()
        except Exception:  # noqa: BLE001
            return None

    def set_backlight(self, on=True):
        self._dsi.backlight(bool(on))

    # -- what the tests read ---------------------------------------------------
    @property
    def _pending(self):
        return None if self._r.pending < 0 else self._r.pending

    @property
    def _front(self):
        return self._r.front

    @property
    def _keep(self):
        return self._r.keep

    @property
    def _stale(self):
        r = self._r
        return [None if r.stale_full[i] else
                [(q.x, q.y, q.w, q.h) for q in r.stale[i][:r.nstale[i]]]
                for i in range(3)]

    @property
    def _bounced(self):
        return self._r.bounced

    @property
    def _bounce(self):
        return True if self._r.bounce else None

    @property
    def _async(self):
        return self._r.async_

    @_async.setter
    def _async(self, on):
        self._r.async_ = bool(on)

    @property
    def _vsync_waits(self):
        return self._r.vsync_waits

    def _on_glass(self):
        return _rot_lib().moy_rot_on_glass(ctypes.byref(self._r))


MOY_ROT_SCRATCH, MOY_ROT_GAME, MOY_ROT_PIC, MOY_ROT_STAMP_DST = 5, 6, 7, 8
