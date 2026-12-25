# Map (grep -n a name to jump there):
#   wamr             fetch and build the fork at the boards' pin, once
#   build            the binding's shim into the host's one library
#   footprint        what a module's run needs, as the kernel counts it
#   usable_free      the free a paged load can use (the Player's fit check)
#   run_command      a command cart: run, start, step, stop
#   start_service    a service cart: start, stop, reap, keep
#   HostWasmRun      one game cart's run: init, tick, audio, pmem, close
"""Build + load the host's libmoy WASM binding (native/moy_wasm/README.md).

The host runs a `"runtime": "wasm"` cart through the same C the boards run:
libmoy's wasm binding (`native/moycore/libmoy/moy_wasm.c`, vendored) over the
run's console (`native/moycore/moycore_run.c`), framed by the kernel's Player
like a Lua run, and WAMR -- the fork the boards vendor, at the commit
`native/moy_wasm/wamr_pin.h` names, built for Linux. There is no wasmtime tier
and no second engine: the shim (`runtime/host/moyhost_wasm.c`) is compiled into
the host's one library (`runtime/host/host_native.py`) wherever WAMR builds, and
this module is its compiled-cart half.

WAMR IS FETCHED, NOT VENDORED, for the host: the boards compile an AOT-only
ESP-IDF subset of it (`native/moy_wasm/wamr/`), and a Linux build needs the
interpreter and the Linux platform layer, which that subset leaves behind on
purpose. So the first build fetches the fork AT THE PIN into
`.build/host_wamr/` (gitignored; `fetch_sources` says from where) and builds
its interpreter with no libc-wasi and no builtin libc -- exactly what moy-spec's
`make wasm-test` does -- and every later build reuses it. The pin is the
boards' own, so a host and a board can never run different runtimes.

How the host EXECUTES a module is host policy (the plan): the boards run a
per-chip AOT module under a provenance key; the host interprets the cart's own
`main.wasm`. Hardware bounds checks are off, so WAMR installs no signal
handler in the Python process: every access is checked in software.

`available()` is False with no C compiler, no `git`, no `cmake`, or no way to
fetch the fork -- and then there are no wasm carts on the host, exactly as
`lua_binding`'s rule says for Lua: the Player shows the runtime-missing panel.
"""

import contextlib
import ctypes
import hashlib
import os
import re
import shutil
import subprocess
import sys

from . import native_build
from .lua_binding import world_cfg
from .lua_ext import cfg_blob, put_scenes
from .moy_wasm_face import NativeSymbol as _NativeSymbol

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = native_build.ROOT
_BINDING_DIR = os.path.join(_ROOT, "native", "moycore", "libmoy")   # moy_wasm.c/.h
_ENGINE_DIR = os.path.join(_ROOT, "native", "moy_wasm")   # moy_wasm_footprint.h
_PIN_H = os.path.join(_ENGINE_DIR, "wamr_pin.h")
WAMR_DIR = os.path.join(_ROOT, ".build", "host_wamr")
WAMR_REPO = "https://github.com/moybyte-org/wasm-micro-runtime.git"

# The interpreter with nothing a cart may not import: no libc-wasi, no builtin libc
# (moy-spec's wasm-test build); software bounds checks, so no SIGSEGV handler
# lands in the Python process; and the Python process's GS register left alone.
WAMR_CMAKE = (
    "-DCMAKE_BUILD_TYPE=Release", "-DWAMR_BUILD_INTERP=1",
    "-DWAMR_BUILD_FAST_INTERP=1", "-DWAMR_BUILD_AOT=0", "-DWAMR_BUILD_JIT=0",
    "-DWAMR_BUILD_FAST_JIT=0", "-DWAMR_BUILD_LIBC_BUILTIN=0",
    "-DWAMR_BUILD_LIBC_WASI=0", "-DWAMR_BUILD_SIMD=0",
    "-DWAMR_DISABLE_HW_BOUND_CHECK=1", "-DWAMR_DISABLE_WRITE_GS_BASE=1",
)


_LIB = [None]
_WHY = [None]                 # why the last build attempt came back empty


def pin():
    """The fork commit the boards' vendored runtime was copied from."""
    with open(_PIN_H, encoding="utf-8") as f:
        m = re.search(r'MOY_WASM_FORK_COMMIT "([0-9a-f]{40})"', f.read())
    if not m:
        raise RuntimeError("no MOY_WASM_FORK_COMMIT in %s" % _PIN_H)
    return m.group(1)


def why_unavailable():
    """The reason the binding did not build this process, or None."""
    return _WHY[0]


def fetch_sources():
    """Where the pinned commit is fetched from, in order: `$MOYBYTE_WAMR_CLONE`,
    the fork clone the boards' copy is vendored from
    (`experiments/wasm_aot/wamr`, which tools/vendor_wamr.py reads too), then
    the fork itself. A local clone first, because it is what the vendored copy
    was taken from and it needs no network."""
    out = []
    for cand in (os.environ.get("MOYBYTE_WAMR_CLONE"),
                 os.path.join(_ROOT, "experiments", "wasm_aot", "wamr")):
        if cand and os.path.exists(os.path.join(cand, ".git")):
            out.append(cand)
    out.append(WAMR_REPO)
    return out


@contextlib.contextmanager
def _locked(path):
    """One builder at a time: parallel test workers share `.build/`."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        try:
            import fcntl
            fcntl.flock(fh, fcntl.LOCK_EX)
        except ImportError:                              # pragma: no cover
            pass
        yield


def _run(cmd, log):
    with open(log, "a") as out:
        out.write("$ %s\n" % " ".join(cmd))
        out.flush()
        return subprocess.run(cmd, stdout=out, stderr=subprocess.STDOUT).returncode


def wamr(verbose=False):
    """(include dir, static library) of WAMR for Linux at the pin, fetched and
    built on first use; None, with the reason in why_unavailable(), when it
    cannot be."""
    commit = pin()
    tag = commit[:12]
    src = os.path.join(WAMR_DIR, "src-" + tag)
    # The configuration names the build directory, and the directory rides
    # the shim's cache key through the link line: another feature set is
    # another library, never a stale one.
    cfg = hashlib.sha256(" ".join(WAMR_CMAKE).encode()).hexdigest()[:8]
    build = os.path.join(WAMR_DIR, "linux-%s-%s" % (tag, cfg))
    lib = os.path.join(build, "libiwasm.a")
    inc = os.path.join(src, "core", "iwasm", "include")
    if os.path.isfile(lib) and os.path.isfile(os.path.join(inc, "wasm_export.h")):
        return inc, lib
    for tool in ("git", "cmake"):
        if shutil.which(tool) is None:
            _WHY[0] = "no `%s` to build WAMR for the host" % tool
            return None
    if native_build.cc() is None:
        _WHY[0] = "no C compiler"
        return None
    log = os.path.join(WAMR_DIR, "build-%s.log" % tag)
    with _locked(os.path.join(WAMR_DIR, ".lock")):
        if os.path.isfile(lib):
            return inc, lib
        stamp = os.path.join(src, ".pin-" + commit)
        if not os.path.isfile(stamp):
            if verbose:
                print("wasm_binding: fetching WAMR %s" % tag, file=sys.stderr)
            shutil.rmtree(src, ignore_errors=True)
            os.makedirs(src)
            if _run(["git", "-C", src, "init", "-q"], log) != 0:
                _WHY[0] = "could not start a WAMR clone (see %s)" % log
                return None
            for origin in fetch_sources():
                if _run(["git", "-C", src, "fetch", "-q", "--depth", "1",
                         origin, commit], log) == 0:
                    break
            else:
                _WHY[0] = ("could not fetch WAMR %s from %s (see %s)"
                           % (tag, " or ".join(fetch_sources()), log))
                return None
            if _run(["git", "-C", src, "checkout", "-q", "FETCH_HEAD"], log) != 0:
                _WHY[0] = "could not check WAMR %s out (see %s)" % (tag, log)
                return None
            head = subprocess.run(["git", "-C", src, "rev-parse", "HEAD"],
                                  capture_output=True, text=True).stdout.strip()
            if head != commit:
                _WHY[0] = "fetched WAMR is %s, the pin is %s" % (head, commit)
                return None
            open(stamp, "w").close()
        if verbose:
            print("wasm_binding: building WAMR %s for Linux" % tag, file=sys.stderr)
        configure = ["cmake", "-S", os.path.join(src, "product-mini", "platforms", "linux"),
                     "-B", build] + list(WAMR_CMAKE)
        if (_run(configure, log) != 0
                or _run(["cmake", "--build", build, "--target", "vmlib",
                         "-j", str(os.cpu_count() or 2)], log) != 0
                or not os.path.isfile(lib)):
            _WHY[0] = "WAMR did not build (see %s)" % log
            return None
    return inc, lib


def vendored():
    """Whether the tree has libmoy's wasm binding to compile."""
    return os.path.isfile(os.path.join(_BINDING_DIR, "moy_wasm.c"))


def build(verbose=False):
    """The host library a compiled cart runs in: the host's one library
    (runtime/host/host_native.py), which carries moyhost_wasm.c beside the Lua run
    and the kernel's Player wherever WAMR builds. Its path, or None with the
    reason in why_unavailable()."""
    if not vendored():
        _WHY[0] = "no vendored moy_wasm.c"
        return None
    if wamr(verbose) is None:
        return None
    from . import host_native
    path = host_native.build(verbose)
    if path is None:
        _WHY[0] = "no C compiler"
    return path


_I, _P, _F, _C = ctypes.c_int, ctypes.c_void_p, ctypes.c_float, ctypes.c_char_p

def _lib():
    if _LIB[0] is None:
        try:
            path = build()
        except Exception as exc:   # noqa: BLE001
            _WHY[0] = str(exc)
            path = None
        if path is None:
            _LIB[0] = False
        else:
            from . import lua_binding
            d = lua_binding._lib()
            if d is None or not hasattr(d, "hw_runtime"):
                _WHY[0] = "the host library has no compiled-cart run"
                _LIB[0] = False
                return None
            # Every function gets its argtypes: one left on the default int
            # conversion truncates a 64-bit pointer, which is a segfault with
            # no traceback rather than a TypeError.
            d.hw_runtime.argtypes = []
            d.hw_runtime.restype = _I
            # (pix, nbytes, w, h, wire, wire_swapped, snap, aq, aq_cap)
            d.hw_new.argtypes = [_P, _I, _I, _I, _P, _I, _P, _P, _I]
            d.hw_new.restype = _P
            d.hw_set_sheet.argtypes = [_P, _P, _I]
            d.hw_set_map.argtypes = [_P, _P, _I, _I, _I]
            d.hw_set_flags.argtypes = [_P, _P, _I]
            d.hw_set_cfg.argtypes = [_P, _P, _I]
            d.hw_set_files.argtypes = [_P, _C, _P, _I]
            d.hw_set_files.restype = _I
            d.hw_set_ring.argtypes = [_P, ctypes.c_uint32]
            d.hw_set_ring.restype = _I
            d.hw_set_app.argtypes = [_P, _C, _I]
            d.hw_set_app.restype = _I
            d.hw_set_exts.argtypes = [_P, ctypes.c_uint32]
            d.hw_set_exts.restype = None
            d.hw_image_put.argtypes = [_P, _C, _C, _I]
            d.hw_image_put.restype = _I
            d.hw_image_put_at.argtypes = [_P, _C, _C, ctypes.c_long, ctypes.c_long]
            d.hw_image_put_at.restype = _I
            d.hw_scene_put.argtypes = [_P, _C, _C, _I]
            d.hw_scene_put.restype = _I
            d.hw_env.argtypes = [_P]
            d.hw_env.restype = _P
            d.hw_load.argtypes = [_P, _C, _C, _I, _P, _I]
            d.hw_load.restype = _I
            d.hw_init.argtypes = [_P, _P, _I]
            d.hw_init.restype = _I
            d.hw_layout.argtypes = [_P, _I, _I, _I, _P, _I]
            d.hw_layout.restype = _I
            d.hw_tick.argtypes = [_P, _F, _I, _P, _I]
            d.hw_tick.restype = _I
            d.hw_retarget.argtypes = [_P, _P]
            d.hw_pmem_image.argtypes = [_P, _P, _I]
            d.hw_pmem_image.restype = _I
            d.hw_pmem_load.argtypes = [_P, _P, _I]
            d.hw_pmem_to.argtypes = [_P, _C]
            d.hw_pmem_to.restype = _I
            d.hw_pmem_flush.argtypes = [_P]
            d.hw_pmem_flush.restype = _I
            d.hw_world.argtypes = [_P, _C, _I, _I]
            d.hw_world.restype = _I
            d.hw_world2d.argtypes = [_P, _P, _P, _I]
            d.hw_world2d.restype = _I
            d.hw_get_view.argtypes = [_P, ctypes.POINTER(_I), ctypes.POINTER(_I)]
            d.hw_get_view.restype = _I
            d.hw_handle.argtypes = [_P]
            d.hw_handle.restype = ctypes.c_uint32
            d.hw_use.argtypes = [_P]
            d.hw_use.restype = _I
            d.hw_free.argtypes = [_P]
            d.hw_snd_mix.argtypes = [_P, _P, _I, _I, _I]
            d.hw_snd_mix.restype = None
            d.hw_snd_counts.argtypes = [_P, _P]
            d.hw_snd_counts.restype = None
            _U64P = ctypes.POINTER(ctypes.c_uint64)
            _U64 = ctypes.c_uint64
            d.hw_footprint.argtypes = [_U64, _U64, _U64, _U64P, _U64P]
            d.hw_footprint.restype = None
            d.hw_interp_footprint.argtypes = [_U64, _U64, _U64, _U64P, _U64P]
            d.hw_interp_footprint.restype = None
            d.hw_usable_free.argtypes = [_U64, _U64, _I, _U64, _U64, _U64]
            d.hw_usable_free.restype = _U64
            d.hw_wasi_start.argtypes = [_C, _I, ctypes.POINTER(_C), _C, ctypes.c_uint32,
                                        ctypes.c_uint32, _C, _P, _I]
            d.hw_wasi_start.restype = _I
            d.hw_wasi_step.argtypes = [ctypes.c_uint32, _P, _I]
            d.hw_wasi_step.restype = _I
            d.hw_wasi_stop.argtypes = [_P, _I]
            d.hw_wasi_stop.restype = _I
            d.hw_wasi_live.argtypes = []
            d.hw_wasi_live.restype = _I
            d.hw_wasi_service.argtypes = [_C, ctypes.c_uint32, _C, _C, _P, _I]
            d.hw_wasi_service.restype = _I
            d.hw_wasi_service_stop.argtypes = [ctypes.c_uint32]
            d.hw_wasi_service_stop.restype = _I
            d.hw_wasi_service_reap.argtypes = [ctypes.POINTER(ctypes.c_uint32),
                                               ctypes.POINTER(ctypes.c_int32), _I]
            d.hw_wasi_service_reap.restype = _I
            d.hw_wasi_service_info.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32),
                                               ctypes.POINTER(ctypes.c_uint32)]
            d.hw_wasi_service_info.restype = _I
            d.hw_wasi_services.argtypes = []
            d.hw_wasi_services.restype = _I
            d.hw_wasi_service_keep.argtypes = [ctypes.c_uint32]
            d.hw_wasi_service_keep.restype = _I
            d.hw_wasi_service_done.argtypes = [ctypes.c_uint32]
            d.hw_wasi_service_done.restype = _I
            d.hw_wasm_missing.argtypes = [_C, ctypes.c_size_t, ctypes.POINTER(_NativeSymbol),
                                          ctypes.c_uint32, _P, ctypes.c_size_t]
            d.hw_wasm_missing.restype = _I
            d.moy_wasm_natives.argtypes = [ctypes.POINTER(ctypes.c_uint32)]
            d.moy_wasm_natives.restype = ctypes.POINTER(_NativeSymbol)
            if not d.hw_runtime():
                _WHY[0] = "WAMR did not initialise"
                _LIB[0] = False
            else:
                _LIB[0] = d
    return _LIB[0] or None


def footprint(memory, module_len, pages_from=0):
    """(total, block): what a load of a `module_len`-byte module for a cart
    declaring `memory` bytes of linear memory takes at its peak, and the
    largest single block it asks for -- the boards' own sizing
    (native/moy_wasm/moy_wasm_footprint.h), compiled into this binding, on a
    board whose blocks from `pages_from` bytes are pages (0: none)."""
    d = _lib()
    if d is None:
        raise RuntimeError("no host wasm binding (%s)" % (why_unavailable() or "?"))
    total, block = ctypes.c_uint64(0), ctypes.c_uint64(0)
    d.hw_footprint(int(memory), int(module_len), int(pages_from), ctypes.byref(total),
                   ctypes.byref(block))
    return total.value, block.value


def interp_footprint(memory, module_len, pages_from=0):
    """`footprint`'s twin for a session with no AOT module -- the one the
    host always runs by (runtime/host/moy_wasm.py): the module file is
    never freed back to the linear memory, so the two are separate,
    simultaneous allocations over the interpreter's own (smaller) pool."""
    d = _lib()
    if d is None:
        raise RuntimeError("no host wasm binding (%s)" % (why_unavailable() or "?"))
    total, block = ctypes.c_uint64(0), ctypes.c_uint64(0)
    d.hw_interp_footprint(int(memory), int(module_len), int(pages_from),
                          ctypes.byref(total), ctypes.byref(block))
    return total.value, block.value


def usable_free(memory, module_len, interp, pages_from, free, room):
    """The free a load of `footprint`'s numbers can count on, `interp` the
    load's shape (True or False, or moy_wasm_footprint.h's MOY_WASM_SHAPE_*
    as an int), where the heap
    has `free` bytes free and its pieces hold `room` bytes of whole pages: a
    board's own answer (moy_wasm_footprint.h's moy_wasm_usable_free, which the
    kernel's VM-stop verdict and the boards' moy_wasm.usable read)."""
    d = _lib()
    if d is None:
        raise RuntimeError("no host wasm binding (%s)" % (why_unavailable() or "?"))
    shape = int(interp) if isinstance(interp, int) else (1 if interp else 0)
    return d.hw_usable_free(int(memory), int(module_len), shape,
                            int(pages_from), int(free), int(room))


def table():
    """The import table this binding registers -- libmoy's moy_wasm.c, the
    boards' own (moy_wasm_natives) -- as each name's WAMR signature by its
    name, which the host holds a module's imports to before it loads one
    (`missing`)."""
    d = _lib()
    if d is None:
        raise RuntimeError("no host wasm binding (%s)" % (why_unavailable() or "?"))
    n = ctypes.c_uint32(0)
    rows = d.moy_wasm_natives(ctypes.byref(n))
    return {rows[i].symbol.decode("utf-8"):
            rows[i].signature.decode("utf-8") if rows[i].signature else None
            for i in range(n.value)}


def missing(head, table=None):
    """`(absent, retyped)`: what the module head `head` imports from "moy"
    that `table` (each name's WAMR signature by name; None: this binding's
    own, `table()`) lacks, and what it holds at another type, each in the
    module's order: the boards' one comparison in C
    (native/moycore/moycore_imports.h), which moycore.wasm_missing answers."""
    d = _lib()
    if d is None:
        raise RuntimeError("no host wasm binding (%s)" % (why_unavailable() or "?"))
    rows, n = None, 0
    if table is not None:
        n = len(table)
        rows = (_NativeSymbol * max(n, 1))()
        for i, (name, sig) in enumerate(table.items()):
            rows[i].symbol = name.encode("utf-8")
            rows[i].signature = sig.encode("utf-8") if sig is not None else None
    head = bytes(head)
    out = ctypes.create_string_buffer(512)
    found = d.hw_wasm_missing(head, len(head), rows, n, out, 512)
    absent, retyped, raw, at = [], [], out.raw, 0
    for _ in range(found):
        end = raw.index(b"\0", at + 1)
        (absent if raw[at:at + 1] == b"A" else retyped).append(raw[at + 1:end].decode("utf-8"))
        at = end + 1
    return absent, retyped


def run_command(path, argv, roots=(), bg_pid=0, budget_ms=0, run=None):
    """A WASI command (native/moy_wasm/moy_wasi.h): the module at `path` run
    as `argv` in the shell session running on this thread, reaching the
    `roots` (folders relative to the store) its permissions grant, its app
    rows answered for `run` (the bytes of a moy_app_run_t, moy_app's `run`;
    None for none), to its end. (its exit status, None), or (TRAPPED, why)
    when it trapped and (REFUSED, why) when it would not run."""
    got = start_command(path, argv, roots, bg_pid, budget_ms, run)
    if got[1] is not None:
        return got
    got = (RUNNING, None)
    while got[0] == RUNNING:
        got = step_command(1000)
    return got


def start_command(path, argv, roots=(), bg_pid=0, budget_ms=0, run=None):
    """`run_command`'s run started, its `_start` on a thread of its own:
    (0, None), or (REFUSED, why). `step_command` serves it and
    `stop_command` ends it; one runs at a time."""
    d = _lib()
    if d is None:
        return REFUSED, "no host wasm binding (%s)" % (why_unavailable() or "?")
    args = (_C * max(1, len(argv)))(*[a.encode() for a in argv])
    joined = b"".join(r.encode() + b"\0" for r in roots) + b"\0"
    err = ctypes.create_string_buffer(256)
    if d.hw_wasi_start(path.encode(), len(argv), args, joined, int(bg_pid), int(budget_ms),
                       _run_bytes(run), err, len(err)) < 0:
        return REFUSED, err.value.decode("utf-8", "replace")
    return 0, None


def _ended(code, err):
    if code < 0:
        return (TRAPPED if code == TRAPPED else REFUSED), err.value.decode("utf-8", "replace")
    return code, None


def step_command(max_ms):
    """The running command's calls served for `max_ms` at most: (RUNNING,
    None) while it goes on, else `run_command`'s answer."""
    err = ctypes.create_string_buffer(256)
    code = _lib().hw_wasi_step(int(max_ms) * 1000, err, len(err))
    return (RUNNING, None) if code == RUNNING else _ended(code, err)


def stop_command():
    """The running command ended as Ctrl-C ends it: `run_command`'s answer,
    130 unless it had exited."""
    err = ctypes.create_string_buffer(256)
    return _ended(_lib().hw_wasi_stop(err, len(err)), err)


def command_live():
    """Whether a command's run is live (a test's leak check)."""
    d = _lib()
    return bool(d is not None and d.hw_wasi_live())


def _run_bytes(run):
    """A moy_app_run_t's bytes for the C, or None for none."""
    return None if run is None else bytes(run)


def start_service(path, pid, app_id, run=None):
    """A WASI service (native/moy_wasm/moy_wasi.h, A SERVICE): the module at
    `path` run as process `pid`, its argv `app_id`, its `_start` on a thread
    of its own, its app rows answered for `run` (as `run_command`'s). None,
    or why it did not start."""
    d = _lib()
    if d is None:
        return "no host wasm binding (%s)" % (why_unavailable() or "?")
    err = ctypes.create_string_buffer(256)
    if d.hw_wasi_service(path.encode(), int(pid), (app_id or "").encode(), _run_bytes(run),
                         err, len(err)) < 0:
        return err.value.decode("utf-8", "replace")
    return None


def stop_service(pid):
    """Service `pid` stopped: its descriptor hung up, killed (137) past its
    time. Its exit status, or -1 for no such service."""
    d = _lib()
    return -1 if d is None else d.hw_wasi_service_stop(int(pid))


REAP_MAX = 16
_REAPED = []                    # the reap's arrays, made once


def reap_services():
    """[(pid, exit status)] of the services that ended, the watchdog run over
    the live ones first."""
    d = _lib()
    if d is None:
        return []
    if not _REAPED:
        _REAPED[:] = [(ctypes.c_uint32 * REAP_MAX)(), (ctypes.c_int32 * REAP_MAX)()]
    pids, codes = _REAPED
    n = d.hw_wasi_service_reap(pids, codes, REAP_MAX)
    return [(pids[i], codes[i]) for i in range(n)]


def service_info(pid):
    """(linear memory bytes, its wakes' time in us) of service `pid`, or None
    once its end is reaped."""
    d = _lib()
    if d is None:
        return None
    mapped, cost = ctypes.c_uint32(0), ctypes.c_uint32(0)
    if d.hw_wasi_service_info(int(pid), ctypes.byref(mapped), ctypes.byref(cost)) < 0:
        return None
    return mapped.value, cost.value


def keep_service(pid):
    """Service `pid` made a Player app's run, whose end the reap leaves to
    its stop: whether there is one."""
    d = _lib()
    return d is not None and d.hw_wasi_service_keep(int(pid)) == 0


def service_done(pid):
    """Whether service `pid`'s `_start` has returned (True for none)."""
    d = _lib()
    return d is None or bool(d.hw_wasi_service_done(int(pid)))


def services_live():
    """How many service records are live (a test's leak check)."""
    d = _lib()
    return 0 if d is None else d.hw_wasi_services()


TRAPPED, REFUSED = -1, -3                # run_command's: moy_wasi.h's MOY_WASI_TRAPPED, and the rest
RUNNING = -100                           # moy_wasi.h's MOY_WASI_RUNNING


SNAP_LEN = 39
SNAP_BTN, SNAP_BTNP, SNAP_BTN_P1, SNAP_BTNP_P1 = 0, 1, 2, 3
SNAP_PLAYERS, SNAP_TIME_MS = 4, 5
SNAP_TOUCH_X, SNAP_TOUCH_Y, SNAP_TOUCH_DOWN, SNAP_TOUCH_MS = 6, 7, 8, 9
SNAP_KEY, SNAP_KEYP, SNAP_TEXTMODE, SNAP_QUIT = 10, 11, 12, 13
SNAP_FACE = 14
SNAP_ROOM_X, SNAP_ROOM_Y, SNAP_ROOM_W, SNAP_ROOM_H = 15, 16, 17, 18
SNAP_SLOT = 19          # touch(1)..touch(4): x, y, flags each
SNAP_KEY_EVENT, SNAP_KEY_PRESS, SNAP_MODS = 31, 32, 33   # an app's keys (moycore_run.h)
SNAP_MATCH = 36         # the ticks of a match simulated, 0 outside one
SNAP_BTN_P0, SNAP_BTNP_P0 = 37, 38       # player 0's own, where SNAP_BTN is any controller's
AQ_SLOTS = 5
AQ_SFX, AQ_MUSIC, AQ_BEEP, AQ_MUSIC_STOP, AQ_SOUND_STOP, AQ_VOLUME = range(6)


class HostWasmRun:
    """One wasm cart run, in the same C the boards run.

    `buf` is the canvas's RGB565 framebuffer, borrowed and never copied,
    `wire` its 64-entry index -> word table (`DeviceCanvas._wire`) and
    `wire_swapped` whether that canvas stores its words byte-swapped (the
    module's `PAL565_WIRE` answers it), which a palette blit's 256 colours must
    match. The shape
    is `lua_binding.HostLuaRun`'s -- `snap`, `tick`, `audio`, `view`, `pmem`,
    `handle`, `close` -- so runtime/host/moycore.py serves a compiled run to
    the boards' glue (`moycore_glue.WasmRun`) as it serves a Lua one."""

    AUDIO_MAX = 32

    @staticmethod
    def available():
        return _lib() is not None

    def __init__(self, buf, w, h, cart_dir, main, pages, sheet=None,
                 tilemap=None, wire=None, wire_swapped=False, flags=None,
                 cfg=None, files=None, writable=None, ring=None, app=None,
                 exts=0, images=None, scenes=None, world=False, snap=None, aq=None,
                 world2d=None):
        """The run reads its pmem from `cart_dir` and, with `world`, its map,
        tile flags and scenes (native/moycore/moycore_files.h, THE RUN'S
        WORLD), in place of `tilemap`, `flags` and `scenes` (a Scenes, or
        its (name, text) pairs in order). `snap` and `aq` are the caller's
        int32 arrays (the glue's), else the run's own."""
        d = _lib()
        if d is None:
            raise RuntimeError("no host wasm binding (%s)" % (why_unavailable() or "?"))
        self._d = d
        self._r = None
        w, h = int(w), int(h)
        self.snap = ((ctypes.c_int32 * SNAP_LEN)() if snap is None
                     else (ctypes.c_int32 * len(snap)).from_buffer(snap))
        self.aq = ((ctypes.c_int32 * (1 + AQ_SLOTS * self.AUDIO_MAX))() if aq is None
                   else (ctypes.c_int32 * len(aq)).from_buffer(aq))
        self._cbuf = (ctypes.c_char * len(buf)).from_buffer(buf)
        self._wire = None
        if wire is not None:
            if len(wire) != 64:
                raise ValueError("wire table must have 64 entries")
            self._wire = (ctypes.c_uint16 * 64)(*(int(c) & 0xFFFF for c in wire))
        self._r = d.hw_new(ctypes.cast(self._cbuf, _P), len(buf), w, h,
                           None if self._wire is None else ctypes.cast(self._wire, _P),
                           1 if wire_swapped else 0, ctypes.cast(self.snap, _P),
                           ctypes.cast(self.aq, _P), len(self.aq))
        if not self._r:
            raise RuntimeError("host wasm: could not open a run (canvas %dx%d "
                               "needs %d bytes, got %d)" % (w, h, w * h * 2, len(buf)))
        if snap is None:
            self.snap[SNAP_PLAYERS] = 1
        self._sheet_ref = self._map_ref = None
        if sheet is not None:
            pix = sheet.pix if hasattr(sheet, "pix") else sheet
            if not isinstance(pix, bytearray):
                pix = bytearray(pix)
            self._sheet_ref = (ctypes.c_char * len(pix)).from_buffer(pix)
            d.hw_set_sheet(self._r, ctypes.cast(self._sheet_ref, _P), len(pix))
        if tilemap is not None:
            cells = tilemap.cells
            if not isinstance(cells, bytearray):
                cells = bytearray(cells)
            self._map_ref = (ctypes.c_char * len(cells)).from_buffer(cells)
            d.hw_set_map(self._r, ctypes.cast(self._map_ref, _P), len(cells),
                         int(tilemap.w), int(tilemap.h))
        if flags is not None:
            blob = bytes(flags)
            d.hw_set_flags(self._r, ctypes.c_char_p(blob), len(blob))
        # A config dict (the glue's, which the boards' moycore encodes in C),
        # or its table already made (lua_ext.cfg_blob).
        blob = bytes(cfg) if isinstance(cfg, (bytes, bytearray)) else cfg_blob(cfg)
        if blob:
            d.hw_set_cfg(self._r, ctypes.c_char_p(blob), len(blob))
        # The cart's written files (moy_files.c, by the cart's folder `files`)
        # and its "writable" entries, NUL-joined.
        if files is not None:
            joined = b"\0".join(e.encode("utf-8") for e in (writable or ()))
            if d.hw_set_files(self._r, os.fsencode(files),
                              ctypes.c_char_p(joined) if joined else None, len(joined)):
                self.close()
                raise MemoryError("host wasm: the store opened no files session")
        # The manifest's "audio_ring": `snd`'s queue depth; one outside the
        # boards' range keeps moy-spec's 2,048, as on a board.
        if ring:
            d.hw_set_ring(self._r, int(ring))
        # The app's run (moy_app's `run()`): what its imports from the app
        # extension serve, and what its load is checked against.
        if app is not None and d.hw_set_app(self._r, bytes(app), len(app)):
            self.close()
            raise ValueError("host wasm: not an app run")
        # The Moybyte extensions the manifest declares (lua_ext.wasm_exts),
        # and the paint images' and scenes' texts their imports read: a
        # {name: text} and a Scenes, as a Lua run is handed them.
        d.hw_set_exts(self._r, int(exts))
        for name, text in (images or {}).items():
            if isinstance(text, tuple):
                folder, at, n = text
                if d.hw_image_put_at(self._r, str(name).encode("utf-8"), os.fsencode(folder), at, n):
                    self.close()
                    raise MemoryError("host wasm: no memory for %s" % name)
            else:
                self._put(d.hw_image_put, name, text)
        if d.hw_world(self._r, os.fsencode(cart_dir), int(bool(world)), int(exts) & 9):
            self.close()
            raise MemoryError("host wasm: no memory for the cart's world")
        if scenes is not None and not world:
            if hasattr(scenes, "names"):
                put_scenes({"_moy_scenes": scenes}, lambda n, t: self._put(d.hw_scene_put, n, t))
            else:
                for name, text in scenes:
                    self._put(d.hw_scene_put, name, text)
        err = ctypes.create_string_buffer(256)
        if world2d is not None and d.hw_world2d(self._r, world_cfg(world2d), ctypes.cast(err, _P), 256):
            msg = err.value.decode("utf-8", "replace")
            self.close()
            raise RuntimeError(msg)
        if d.hw_load(self._r, os.fsencode(cart_dir), os.fsencode(main),
                     int(pages or 0), ctypes.cast(err, _P), 256):
            msg = err.value.decode("utf-8", "replace")
            self.close()
            raise RuntimeError(msg)

    def _put(self, put, name, text):
        if not isinstance(text, (str, bytes)):
            return
        raw = text.encode("utf-8") if isinstance(text, str) else bytes(text)
        if put(self._r, str(name).encode("utf-8"), raw, len(raw)):
            self.close()
            raise MemoryError("host wasm: no memory for %s" % name)

    def env(self):
        """The engine's handle this run's imports are called with (its exec
        env): what the app extension's natives find the run's grant by."""
        return self._d.hw_env(self._r)

    def layout(self, w, h, fs):
        """The cart's exported `_layout(w, h, fs)`: True called, False none,
        or the trap's text."""
        err = ctypes.create_string_buffer(256)
        rc = self._d.hw_layout(self._r, int(w), int(h), int(fs), ctypes.cast(err, _P), 256)
        if rc < 0:
            return err.value.decode("utf-8", "replace") or "the cart trapped"
        return rc > 0

    def init(self):
        """The cart's _init. None, or the trap's text."""
        err = ctypes.create_string_buffer(256)
        if self._d.hw_init(self._r, ctypes.cast(err, _P), 256):
            return err.value.decode("utf-8", "replace") or "the cart trapped"
        return None

    def tick(self, dt, draw=True):
        """_update, then _draw unless `draw` is False (#217). None, or the
        trap's text -- after which the run never calls the cart again and the
        canvas holds no partial frame."""
        err = ctypes.create_string_buffer(256)
        if self._d.hw_tick(self._r, ctypes.c_float(dt), 1 if draw else 0,
                           ctypes.cast(err, _P), 256):
            return err.value.decode("utf-8", "replace") or "the cart trapped"
        return None

    def retarget(self, buf):
        self._cbuf = (ctypes.c_char * len(buf)).from_buffer(buf)
        self._d.hw_retarget(self._r, ctypes.cast(self._cbuf, _P))

    def audio(self):
        """Drain the queue: [(op, a, b, c, d), ...] in the order the cart
        made them."""
        n = self.aq[0]
        out = []
        for i in range(n):
            p = 1 + i * AQ_SLOTS
            out.append(tuple(self.aq[p:p + AQ_SLOTS]))
        self.aq[0] = 0
        return out

    def snd_mix(self, out, nframes, rate, master):
        """Add `nframes` of the cart's `snd` stream into `out`, a bytearray of
        signed 16-bit mono the host's output renders at `rate` Hz, at the
        master level (0..7). The stream plays at its own 22050 Hz whatever
        `rate` is, and drains as fast as the output takes it."""
        nframes = min(int(nframes), len(out) // 2)
        if nframes <= 0 or not self._r:
            return
        buf = (ctypes.c_char * len(out)).from_buffer(out)
        self._d.hw_snd_mix(self._r, ctypes.cast(buf, _P), nframes, int(rate), int(master))

    def snd_counts(self):
        """(queued, played, starved, room): frames the cart's `snd` queued,
        frames the output mixed out, output frames that found the queue empty
        after the stream began, and the queue's room now."""
        c = (ctypes.c_uint32 * 4)()
        self._d.hw_snd_counts(self._r, ctypes.cast(c, _P))
        return tuple(c)

    def pmem(self):
        img = (ctypes.c_int32 * 256)()
        dirty = self._d.hw_pmem_image(self._r, ctypes.cast(img, _P), 256)
        return bool(dirty), list(img)

    def pmem_load(self, cells):
        img = (ctypes.c_int32 * 256)(*[int(c) for c in list(cells)[:256]])
        self._d.hw_pmem_load(self._r, ctypes.cast(img, _P), 256)

    def pmem_to(self, path):
        """Whether the run now saves its pmem at `path` while it plays
        (moycore_run_pmem_to)."""
        return bool(self._d.hw_pmem_to(self._r, os.fsencode(path) if path else None))

    def pmem_flush(self):
        """The run's pmem saved now where it moved, and the save waited out:
        0, or the save's error."""
        return self._d.hw_pmem_flush(self._r) if self._r else 0

    def view(self):
        """(w, h) as the cart last declared with view(), or None."""
        w, h = _I(0), _I(0)
        if self._d.hw_get_view(self._r, ctypes.byref(w), ctypes.byref(h)):
            return (w.value, h.value)
        return None

    def handle(self):
        """The run's handle, its console's row (moycore_run_handle), or 0
        once it has gone."""
        return self._d.hw_handle(self._r) if getattr(self, "_r", None) else 0

    def use(self):
        """The run's row made current, the row the kernel's Player ticks:
        whether it is still there."""
        return bool(getattr(self, "_r", None)) and bool(self._d.hw_use(self._r))

    def close(self):
        if getattr(self, "_r", None):
            self._d.hw_free(self._r)
            self._r = None
