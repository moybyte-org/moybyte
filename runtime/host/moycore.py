"""`moycore` on CPython: the module surface the boards' glue drives
(device/moycore_glue.py over native/moycore/modmoycore.c), by ctypes over the
host's Lua run (runtime/host/lua_binding.py), so the host runs a Lua cart through
the same glue, the same C and the kernel's Player as a board. A VM's
`import moycore` is the native module, which always wins over this file.

The Lua half only: a compiled cart's run on the host is runtime/host/wasm_host.py's.
Raises ImportError where the host cannot build the binding, as a build without
the native module has none.
"""

from __future__ import annotations

import lua_binding as _lb            # type: ignore[no-redef]

if not _lb.HostLuaRun.available():
    raise ImportError("moycore: no host Lua binding (a C compiler builds it)")

SNAP_LEN = _lb.SNAP_LEN
for _n in dir(_lb):
    if _n.startswith(("SNAP_", "AQ_")):
        globals()[_n] = getattr(_lb, _n)
TICK_DRAW = 1
WORLD_OWN = 1       # run_begin's map: the run reads its world from its folder

_RUNS = {}          # handle -> HostLuaRun, the runs open at once
_CUR = [0]          # the current run's handle: what every verb below acts on


def _prune():
    for h in [h for h, r in _RUNS.items() if r.handle() != h]:
        del _RUNS[h]               # the C took its row back (moyhost_lua.c)
        if _CUR[0] == h:
            _CUR[0] = 0


def _cur():
    return _RUNS.get(_CUR[0])


def _run():
    r = _cur()
    if r is None:
        raise RuntimeError("moycore: no run")
    return r


class _Map:
    __slots__ = ("cells", "w", "h")

    def __init__(self, cells, w, h):
        self.cells, self.w, self.h = cells, w, h


def run_begin(fb, w, h, wire, sheet_pix, map_cells, map_w, map_h, snap, aq,
              pmem_img, cfg, flags, vm, app=None, cart=None):
    """The console over the caller's buffers and the VM opened on it, as the
    boards' run_begin, in a row of its own beside the runs open: its handle,
    which `use` makes current again. `cfg` is lua_ext.cfg_blob's bytes,
    `app` the app's run (moy_app's `run()`) or None; `cart`, the cart's
    folder or None, is whose scripts `load` runs after its chunks, and where
    the run reads its pmem and, with `map_cells` WORLD_OWN, its map, tile
    flags and scenes (native/moycore/moycore_files.h, THE RUN'S WORLD)."""
    if not vm:
        raise RuntimeError("moycore: a compiled cart runs on wasm_host here")
    world = isinstance(map_cells, int)
    if world and not cart:
        raise ValueError("run_begin: WORLD_OWN wants the cart's folder")
    r = _lb.HostLuaRun(fb, w, h, sheet_pix,
                       _Map(map_cells, map_w, map_h) if map_cells is not None and not world
                       else None,
                       wire=wire, flags=None if world else flags, snap=snap, aq=aq,
                       cfg=cfg, app=app, folder=cart, world=world)
    if pmem_img is not None and not cart:
        r.pmem_load(pmem_img)
    r.cart = cart
    _prune()
    h = r.handle()
    _RUNS[h] = r
    _CUR[0] = h
    return h


def use(h):
    """Run `h` made current: True, or False when it has closed."""
    r = _RUNS.get(h)
    if r is None or r.handle() != h:
        _prune()
        return False
    _CUR[0] = h
    return True


def runs():
    return _lb.play_lib().hl_runs()


def heap(h):
    r = _RUNS.get(h)
    return r.heap() if r is not None and r.handle() == h else None


# -- the Lua tier's services (native/moycore/moycore_svc.h) --------------------

_SVC_ERR = (0, 9, 28, 12, 22)          # STALE EBADF, FULL ENOSPC, NOMEM, BAD EINVAL


def _svc_check(rc):
    if rc:
        import errno
        import os
        e = _SVC_ERR[rc] if 0 < rc < len(_SVC_ERR) else errno.EIO
        raise OSError(e, os.strerror(e))


def _bytes(s):
    return s.encode() if isinstance(s, str) else bytes(s)


def svc_start(pid, name, src, env=None, app=None, start_ms=0):
    """Service `pid` started (moycore_svc_start): its handle. `src` is its
    one script, or its scripts as (text, chunkname) pairs in load order
    (a None chunkname the service's own);
    `env` what the console hands it, the JSON text [values, calls], or None;
    `app` its app's run, moy_app's `run()` bytes, or None; `start_ms` its
    start's limit of CPU (0: a service's, MOYCORE_SVC_STOP_MS)."""
    pairs = [(src, None)] if isinstance(src, (str, bytes)) else list(src)
    chunks = (_lb.SvcChunk * len(pairs))()
    for i, (text, chunk) in enumerate(pairs):
        b = _bytes(text)
        chunks[i].src, chunks[i].n = b, len(b)
        chunks[i].name = _bytes(chunk) if chunk is not None else None
    e = env.encode() if isinstance(env, str) else env
    h = _lb.ctypes.c_uint32()
    _svc_check(_lb.play_lib().moycore_svc_start(pid, name.encode(), chunks, len(pairs), e,
                                                len(e) if e is not None else 0,
                                                bytes(app) if app is not None else None,
                                                start_ms, _lb.ctypes.byref(h)))
    return h.value


def svc_stop(h):
    _svc_check(_lb.play_lib().moycore_svc_stop(h))


def svc_info(h):
    """(state, exit, heap, cpu_us, strikes, why, wakes, mail, need), or None
    for a stale handle."""
    i = _lb.SvcInfo()
    if _lb.play_lib().moycore_svc_info(h, _lb.ctypes.byref(i)):
        return None
    return (i.state, i.exit, i.heap, i.cpu_us, i.strikes, i.why.decode("utf-8", "replace"),
            i.wakes, i.mail, i.need)


def svc_reap(h):
    _svc_check(_lb.play_lib().moycore_svc_reap(h))


def svc_tasks():
    return bool(_lb.play_lib().moycore_svc_tasks())


def svc_step():
    return _lb.play_lib().moycore_svc_step()


def svc_reset():
    _lb.play_lib().moycore_svc_reset()


def svc_budget():
    """(the board's budget for every service's state, None where it sets
    none; the bytes they hold now): moycore_svc.h's THE BUDGET."""
    held = _lb.ctypes.c_uint32()
    budget = _lb.play_lib().moycore_svc_budget(_lb.ctypes.byref(held))
    return (budget or None), held.value


def svc_room():
    """THE FLOOR as the board has it, (internal free, floor, a service's
    COST, FIRST), or None where it sets none: moycore_svc.h's (the host
    sets none)."""
    v = [_lb.ctypes.c_uint32() for _ in range(4)]
    if not _lb.play_lib().moycore_svc_room(*(_lb.ctypes.byref(x) for x in v)):
        return None
    return tuple(x.value for x in v)


def register(name, fn):
    _run().register(name, fn)


def image_put(name, text):
    _run().image_put(name, text)


def scene_put(name, text):
    _run().scene_put(name, text)


def layer_bind(buf, w, h):
    _run().layer_bind(buf, w, h)


def layer_restore(state):
    _run().layer_restore(state)


def exec(src, name):  # noqa: A001 -- the module's verb is named exec on a board
    return _run().exec(src, name)


def own(pid):
    return _run().own(pid)


def call(fn, args):
    return _run().call(fn, args)


def load(chunks, layout=None):
    r = _run()
    return r.load(chunks, layout, r.cart)


def layout(w, h, fs):
    r = _cur()
    return r.layout(w, h, fs) if r is not None else False


def tick(dt, draw=True):
    return _run().tick(dt, draw)


def tick_split(out=None):
    u, d = _lb.ctypes.c_uint32(0), _lb.ctypes.c_uint32(0)
    _lb.play_lib().hl_split(_lb.ctypes.byref(u), _lb.ctypes.byref(d))
    if out is None:
        return (u.value, d.value)
    out[0], out[1] = u.value, d.value
    return out


def retarget(buf):
    _run().retarget(buf)


def flag_xor(n, mask):
    r = _cur()
    if r is not None:
        r.flag_xor(n, mask)


def view():
    r = _cur()
    return r.view() if r is not None else None


def active():
    return _cur() is not None


def get_global(name):
    r = _cur()
    return r.get_global(name) if r is not None else None


def get_global_len(name):
    r = _cur()
    return r.get_global_len(name) if r is not None else None


def lua_files(path, writable):
    """The current run's files (native/moycore/moycore_files.h): the cart's
    folder and its "writable" entries NUL-joined (None for none); whether
    the store opened."""
    return _run().files(path, writable)


def sheet_read(pix, path):
    """modmoycore.c's sheet_read: the .moygfx file at `path` decoded into
    the sheet `pix` in C (moycore_files_sheet); its rows, or -1."""
    arr = (_lb.ctypes.c_char * len(pix)).from_buffer(pix)
    return _lb._lib().moycore_files_sheet(path.encode(), _lb.ctypes.cast(arr, _lb.ctypes.c_void_p),
                                          len(pix))


class CartFiles:
    """A Python cart's files (native/moycore/moycore_files.h), modmoycore.c's
    CartFiles by ctypes: the cart's folder and its "writable" entries
    NUL-joined (None for none); OSError when the store cannot be opened."""

    def __init__(self, path, writable):
        self._d = d = _lb._lib()
        w = writable.encode() if writable else None
        self._s = d.moycore_files_open(path.encode(), w, len(w) if w else 0)
        if not self._s:
            raise OSError("moycore_files_open")

    def read(self, name, offset, n):
        raw = name.encode() if isinstance(name, str) else bytes(name)
        if offset < 0 or n == 0:
            return b""
        have = self._d.moycore_files_read(self._s, raw, len(raw), offset, None, 0)
        size = max(have, 0) if n < 0 else min(max(have, 0), n)
        if not size:
            return b""
        out = _lb.ctypes.create_string_buffer(size)
        got = self._d.moycore_files_read(self._s, raw, len(raw), offset, out, size)
        return out.raw[:max(0, min(got, size))]

    def write(self, path, data):
        raw = path.encode() if isinstance(path, str) else bytes(path)
        data = data.encode() if isinstance(data, str) else bytes(data)
        return self._d.moycore_files_write(self._s, raw, len(raw), data, len(data))

    def erase(self, path):
        raw = path.encode() if isinstance(path, str) else bytes(path)
        return self._d.moycore_files_erase(self._s, raw, len(raw))

    def list(self, prefix):
        raw = prefix.encode() if isinstance(prefix, str) else bytes(prefix)
        out, name, i = [], _lb.ctypes.create_string_buffer(256), 0
        while True:
            r = self._d.moycore_files_list(self._s, raw, len(raw), i, name, 256)
            if r < 0:
                return out
            if r <= 256:
                out.append(name.raw[:r].decode("utf-8", "replace"))
            i += 1

    def close(self):
        if self._s:
            self._d.moycore_files_close(self._s)
            self._s = None


def pmem_to(path):
    """Whether the run now saves its pmem at `path` while it plays, from the
    frame it ends with (native/moycore/moycore_run.h); "" or None: never."""
    r = _cur()
    return r is not None and r.pmem_to(path)


def pmem_flush():
    """The run's pmem saved now where it moved, and the save waited out:
    0, or the save's error."""
    r = _cur()
    return r.pmem_flush() if r is not None else 0


def pmem_image(out):
    """Fill `out` (256 int32) with the run's pmem; whether it moved."""
    r = _cur()
    if r is None:
        return False
    dirty, img = r.pmem()
    for i in range(min(len(out), 256)):
        out[i] = img[i]
    return dirty


def close():
    """The current run closed."""
    r = _RUNS.pop(_CUR[0], None)
    _CUR[0] = 0
    if r is not None:
        r.close()
