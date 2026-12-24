"""`moycore` on CPython: the module surface the boards' glue drives
(device/moycore_glue.py over native/moycore/modmoycore.c), by ctypes over the
host's Lua run (runtime/host/lua_binding.py), so the host runs a Lua cart through
the same glue, the same C and the kernel's Player as a board. A VM's
`import moycore` is the native module, which always wins over this file.

Both halves: a Lua run over the host's Lua binding, and a compiled cart's
(`run_begin` with no VM, then `wasm_open`) over its wasm binding
(runtime/host/wasm_binding.py), where WAMR builds for the host -- `WASM`
answers that, as a board's build answers it. The host's engine is the
interpreter for every module (runtime/host/moy_wasm.py, CHIP None), so
`wasm_interp` names no cause. Raises ImportError where the host cannot build
the Lua binding, as a build without the native module has none.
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
        r = _RUNS.pop(h)           # the C took its row back (moyhost_lua.c)
        if isinstance(r, _Compiled):
            r.close()              # ...and the run over it goes with it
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


def __getattr__(name):
    if name == "WASM":
        # 1 when the host's compiled-cart run builds and loads (WAMR for the
        # host): a board's build flag, asked when a console maps its runtimes.
        import wasm_binding
        return int(wasm_binding.HostWasmRun.available())
    raise AttributeError(name)


_SPEAKER = [None]   # the console's mix every compiled run's `snd` stream adds into


def speaker(out):
    """The console's mix (audio_session.PcmPump) each compiled run's own
    `snd` stream is added into while the run is open, beside every other
    open run's: the host's speaker mixer, where a board's streams go to
    moy_audio's (`_Compiled.open`, `close`)."""
    _SPEAKER[0] = out


_NEXT = [0]         # a compiled run's handle: negative, apart from the C rows'


class _Compiled:
    """A compiled run in its row of the runs open: the console's buffers
    `run_begin` was handed, the images, scenes and pmem file put before
    `wasm_open`, then the run itself (wasm_binding.HostWasmRun), whose C
    opens the console with the module."""

    def __init__(self, console):
        _NEXT[0] -= 1
        self.h = _NEXT[0]
        self.console = console
        self.images = {}
        self.scenes = []
        self.world = None
        self.pmem_path = None
        self.run = None
        self.closed = False

    def handle(self):
        if self.closed:
            return 0
        return self.h if self.run is None or self.run.handle() else 0

    def use(self):
        return self.run is None or self.run.use()

    def image_put(self, name, text):
        self.images[name] = text

    def scene_put(self, name, text):
        self.scenes.append((name, text))

    def world2d(self, settings):
        self.world = settings

    def world2d_digest(self):
        import lua_binding
        self.use()
        return lua_binding.play_lib().moycore_lua_world2d_digest()

    def open(self, path, main, pages, swapped, writable, ring, app, lay, exts):
        c = self.console
        from wasm_binding import HostWasmRun
        self.run = r = HostWasmRun(
            c["fb"], c["w"], c["h"], path, main, pages, sheet=c["sheet"],
            tilemap=c["map"], wire=c["wire"], wire_swapped=swapped, flags=c["flags"],
            cfg=c["cfg"], files=path, writable=writable, ring=ring, app=app,
            exts=exts, images=self.images or None, scenes=self.scenes,
            world=c["world"], snap=c["snap"], aq=c["aq"], world2d=self.world)
        self.images = self.scenes = None
        r.pmem_to(self.pmem_path)
        # _layout, then _init, as a Lua run's load() runs them: the glue's
        # `init` hook has nothing left to do, and a trap in either is a
        # start error. Both under the runaway watch, as moycore_wasm_begin
        # runs a board's (moy_play.h).
        import moy_play
        moy_play.watch_open()
        try:
            err = r.layout(*lay) if lay is not None else None
            if not isinstance(err, str):
                err = r.init()
        finally:
            stuck = moy_play.watch_shut()
        err = stuck or err
        if err:
            return err
        sp = _SPEAKER[0]
        if sp is not None:
            sp.streams.append(r)
        return None

    def _live(self):
        if self.run is None:
            raise RuntimeError("moycore: the compiled run is not open")
        return self.run

    def tick(self, dt, draw=True):
        return self._live().tick(dt, draw)

    def layout(self, w, h, fs):
        return self._live().layout(w, h, fs)

    def retarget(self, buf):
        self._live().retarget(buf)

    def view(self):
        return self.run.view() if self.run is not None else None

    def pmem_to(self, path):
        if self.run is None:
            self.pmem_path = path
            return bool(path)
        return self.run.pmem_to(path)

    def pmem_flush(self):
        return self.run.pmem_flush() if self.run is not None else 0

    def pmem(self):
        if self.run is None:
            return False, [0] * 256
        return self.run.pmem()

    def get_global(self, name):
        return None

    def get_global_len(self, name):
        return None

    def exec(self, src, name):
        return "a compiled cart has no chunks to run"

    def call(self, fn, args):
        return "a compiled cart has no chunks to run"

    def menu_rows(self):
        return []

    def flag_xor(self, n, mask):
        pass

    def heap(self):
        return None

    def snd_counts(self):
        return self._live().snd_counts()

    def close(self):
        self.closed = True
        r, self.run = self.run, None
        if r is None:
            return
        sp = _SPEAKER[0]
        if sp is not None and r in sp.streams:
            sp.streams.remove(r)
        r.close()


def run_begin(fb, w, h, wire, sheet_pix, map_cells, map_w, map_h, snap, aq,
              pmem_img, cfg, flags, vm, app=None, cart=None):
    """The console over the caller's buffers and the VM opened on it, as the
    boards' run_begin, in a row of its own beside the runs open: its handle,
    which `use` makes current again. `cfg` is lua_ext.cfg_blob's bytes,
    `app` the app's run (moy_app's `run()`) or None; `cart`, the cart's
    folder or None, is whose scripts `load` runs after its chunks, and where
    the run reads its pmem and, with `map_cells` WORLD_OWN, its map, tile
    flags and scenes (native/moycore/moycore_files.h, THE RUN'S WORLD).
    `vm` False is a compiled cart's console, which `wasm_open` opens with
    its module."""
    world = isinstance(map_cells, int)
    if world and not cart:
        raise ValueError("run_begin: WORLD_OWN wants the cart's folder")
    if not vm:
        r = _Compiled({"fb": fb, "w": w, "h": h, "wire": wire, "sheet": sheet_pix,
                       "map": (_Map(map_cells, map_w, map_h)
                               if map_cells is not None and not world else None),
                       "flags": None if world else flags, "cfg": cfg, "world": world,
                       "snap": snap, "aq": aq})
        _prune()
        _RUNS[r.h] = r
        _CUR[0] = r.h
        return r.h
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
    if isinstance(r, _Compiled):
        r.use()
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
                                                start_ms, None, _lb.ctypes.byref(h)))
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


def world2d(settings):
    return _run().world2d(settings)


def world2d_digest():
    return _run().world2d_digest()


def call(fn, args):
    return _run().call(fn, args)


def menu_rows():
    return _run().menu_rows()


def menu(index):
    _run().menu(index)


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


def flags_read(flags, dir):
    """modmoycore.c's flags_read: the tile flags of the cart in folder `dir`
    decoded into `flags` in C (moycore_files_flags); False for no file."""
    arr = (_lb.ctypes.c_char * len(flags)).from_buffer(flags)
    return bool(_lb._lib().moycore_files_flags(
        dir.encode(), _lb.ctypes.cast(arr, _lb.ctypes.c_void_p), len(flags)))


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
    cells = memoryview(out).cast("B").cast("i")
    for i in range(min(len(cells), 256)):
        cells[i] = img[i]
    return dirty


# -- the compiled cart (native/moycore/moycore_wasm.c's verbs) ----------------

def wasm_open(path, main, pages, chip, fmt, swapped, unsigned_ok, writable, ring,
              app, lay, exts):
    """The current run's module opened on its console (`run_begin` with no
    VM): main.wasm in folder `path` with `pages` of memory, `writable` its
    "writable" entries NUL-joined (None for none), `ring` its audio_ring,
    `app` its app's run, `lay` the surface its `_layout` is first called
    with (None: none), `exts` its extensions (lua_ext.wasm_exts); then
    `_layout` and `_init`. None, or the error text. The host's engine
    interprets main.wasm itself, so `chip`, `fmt` and `unsigned_ok`, which
    choose and admit a board's compiled module, choose nothing here."""
    del chip, fmt, unsigned_ok
    r = _run()
    if not isinstance(r, _Compiled) or r.run is not None:
        raise RuntimeError("moycore: wasm_open wants a run begun with no VM")
    return r.open(path, main, int(pages), bool(swapped),
                  writable.split("\0") if writable else None, ring, app, lay, exts)


def wasm_interp():
    """Why the open run plays on the interpreter, or None: the host's engine
    interprets every module, which is its full speed, not a fallback."""
    return None


def wasm_table():
    """The import table a compiled run links against, each name's WAMR
    signature by name (wasm_binding.table)."""
    import wasm_binding
    return wasm_binding.table()


def wasm_missing(folder, main):
    """None, or `(absent, retyped)`: what the module `main` of the cart in
    `folder` imports that the table lacks or holds at another type
    (wasm_binding.missing over its head, moy_play.wasm_head), as a board's
    moycore.wasm_missing answers; None with nothing missing or no module."""
    import moy_play
    import wasm_binding
    try:
        head = moy_play.wasm_head(folder + "/" + main)
    except OSError:
        return None
    got = wasm_binding.missing(head)
    return got if got[0] or got[1] else None


def snd_counts():
    """The open compiled run's `snd` stream as wasm_binding.HostWasmRun
    counts it: (queued, played, starved, room)."""
    r = _run()
    if not isinstance(r, _Compiled):
        raise RuntimeError("moycore: no compiled run")
    return r.snd_counts()


def close():
    """The current run closed."""
    r = _RUNS.pop(_CUR[0], None)
    _CUR[0] = 0
    if r is not None:
        r.close()
