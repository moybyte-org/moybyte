"""The host's native (ELF) tier (native/moy_elf/README.md): a module the SDK
built for the host, run through the boards' C -- the verdict, the process, the
OS table's rows (native/moy_elf/moy_os.c) -- over the host's dynamic loader
(runtime/host/moyhost_elf.c), in the host's one library
(runtime/host/host_native.py).

`command` is a native command's run in the shell session on this thread,
as the boards' `moy_elf.command` is (runtime/run/elf_run.py runs either);
`service`, `reap`, `stop` and `info` are a native service's life; `on_net`
names who holds the network for a process's sockets, which are the host's.
"""

import ctypes
import os

from . import native_build
from .moy_elf_face import moy_os_fault_t as Fault, moy_os_info_t as Info, moy_os_stats_t as Stats
from .moy_app_face import moy_app_run_t as _Run

_HERE = os.path.dirname(os.path.abspath(__file__))
_NATIVE = os.path.join(native_build.ROOT, "native")
_ELF = os.path.join(_NATIVE, "moy_elf")

PART = native_build.Part("elf", (
    "moy_os.h", "moy_os_int.h", "moy_rows565.h", "moy_os.c", "moy_os_files.c", "moy_os_net.c", "moy_os_proc.c",
    "moy_os_table.h", "moy_os_rows.h", "moy_os_table.c",
    "moy_elf.h", "moy_elf_check.c", "moyhost_elf.c", "moy_ota.h", "moy_sha256.h",
    "moy_sh.h", "moy_sh_board.h", "moy_sh_prog.h", "moy_log.h", "moy_proc.h", "moy_proc_exit.h", "moy_evq.h",
    "moy_super.h", "moy_behind.h", "moy_vmq.h", "moy_app.h", "moy_app_rows.h", "moy_app_run.h"),
    (_ELF, _HERE, os.path.join(_NATIVE, "moy_sh"), os.path.join(_NATIVE, "moy_kernel"),
     os.path.join(_NATIVE, "moy_input"), os.path.join(_NATIVE, "moy_net"),
     os.path.join(_NATIVE, "moy_app"), os.path.join(_NATIVE, "moy_spine"),
     os.path.join(_NATIVE, "moy_store"), os.path.join(_NATIVE, "moy_png")))

TRAPPED, REFUSED = -1, -3       # moy_os.h's MOY_OS_REFUSED; a host module that faults takes the process

_C, _I, _P, _U32 = ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32
_LIB = [None]
NET = 1                 # moy_os.h's MOY_OS_NET
SOUND_ROW = 5           # moy_os.h's MOY_OS_SOUND_ROW: int32 a queued audio verb
UNSIGNED = 2            # moy_os.h's MOY_OS_UNSIGNED: the consent admits an unsigned module
_NET_FN = ctypes.CFUNCTYPE(None, _P, _U32, _I)
_NET = [None]           # the hook, kept alive while the library holds it


def _lib():
    if _LIB[0] is None:
        from . import host_native
        path = host_native.build()
        if path is None:
            _LIB[0] = False
            return None
        d = ctypes.CDLL(path)
        d.hl_elf_command.argtypes = [_C, _I, ctypes.POINTER(_C), _C, _U32, _C, _U32, _U32, _U32,
                                     _C, _C, _I]
        d.hl_elf_command.restype = _I
        d.hl_elf_start.argtypes = [_C, _I, ctypes.POINTER(_C), _C, _U32, _C, _U32, _U32, _C, _C,
                                   _I]
        d.hl_elf_start.restype = _I
        d.moy_os_command_step.argtypes = [_U32, _U32]
        d.moy_os_command_step.restype = _I
        d.moy_os_command_stop.argtypes = [_U32]
        d.moy_os_command_stop.restype = _I
        d.hl_elf_service.argtypes = [_C, _U32, _C, _U32, _C, _C, _I]
        d.hl_elf_service.restype = _I
        d.hl_elf_check.argtypes = [_C, _U32, _C, _I]
        d.hl_elf_check.restype = _I
        d.moy_os_reap.argtypes = [ctypes.POINTER(_U32), ctypes.POINTER(ctypes.c_int32), _U32]
        d.moy_os_reap.restype = _U32
        d.moy_os_late.argtypes = []
        d.moy_os_late.restype = _U32
        d.moy_os_stop.argtypes = [_U32]
        d.moy_os_stop.restype = _I
        d.moy_os_services_end.argtypes = []
        d.moy_os_services_end.restype = _U32
        d.moy_os_info.argtypes = [_U32, ctypes.POINTER(Info)]
        d.moy_os_info.restype = _I
        d.moy_os_stats.argtypes = [ctypes.POINTER(Stats)]
        d.moy_os_stats.restype = None
        d.moy_os_unsaved.restype = ctypes.c_bool
        d.moy_os_set_net.argtypes = [_NET_FN, _P]
        d.moy_os_set_net.restype = None
        d.hl_elf_game.argtypes = [_C, _U32, _C, _U32, _I, _I, _I, _C, _C, ctypes.c_size_t,
                                  _C, _C, ctypes.c_size_t, _P, _I, _C, _I]
        d.hl_elf_game.restype = _I
        d.moy_os_game_frame.argtypes = [_U32, _U32, _U32, _U32, _U32, _P, _I]
        d.moy_os_game_frame.restype = _I
        d.moy_os_game_serve.argtypes = [_U32, _U32]
        d.moy_os_game_serve.restype = _I
        d.moy_os_game_screen.argtypes = [_U32, ctypes.POINTER(_I), ctypes.POINTER(_I),
                                         ctypes.POINTER(_I)]
        d.moy_os_game_screen.restype = _P
        d.moy_screen_slot_wire.argtypes = [_U32, _P, _I, _P, _I]
        d.moy_screen_slot_wire.restype = _I
        d.moy_screen_slot_lut.argtypes = [_U32, _P, _P, _I]
        d.moy_screen_slot_lut.restype = _I
        d.moy_screen_slot_size.argtypes = [_U32, ctypes.POINTER(_I), ctypes.POINTER(_I),
                                           ctypes.POINTER(_I)]
        d.moy_screen_slot_size.restype = _I
        d.moy_os_game_stop.argtypes = [_U32]
        d.moy_os_game_stop.restype = _I
        d.moy_os_game_sound.argtypes = [_U32, _P, _I]
        d.moy_os_game_sound.restype = _I
        d.moy_os_game_snd.argtypes = [_U32, _P, _I]
        d.moy_os_game_snd.restype = _I
        d.moy_os_game_pmem.argtypes = [_U32, _P]
        d.moy_os_game_pmem.restype = _I
        d.moy_os_faults.argtypes = [ctypes.POINTER(Fault), _U32]
        d.moy_os_faults.restype = _U32
        _LIB[0] = d
    return _LIB[0] or None


def available():
    return _lib() is not None


# The chip a module for this console is built for (tools/elf_cart.py).
CHIP = "host"


def command(path, argv, roots=None, pid=0, cid="", bg_pid=0, budget_ms=0, flags=0, run=None):
    """A native command, as the boards' `moy_elf.command`: the module at
    `path` run as `argv` in the shell session running on this thread,
    reaching `roots` (folders relative to the store, each ending in a NUL;
    None for none), with what `flags` grants (NET: its sockets; UNSIGNED: a
    module with no signature runs), its app calls answered for `run` (the
    bytes of a moy_app_run_t, moy_app's `run`; None for none). (exit
    status, None), or (REFUSED, why)."""
    d = _lib()
    if d is None:
        return REFUSED, "no host library"
    args = (_C * max(1, len(argv)))(*[a.encode() for a in argv])
    err = ctypes.create_string_buffer(256)
    code = d.hl_elf_command(path.encode(), len(argv), args, (roots or "").encode() + b"\0",
                            int(pid), (cid or "").encode(), int(bg_pid), int(budget_ms),
                            int(flags), _run(run), err, len(err))
    if code < 0:
        return REFUSED, err.value.decode("utf-8", "replace")
    return code, None


def start(path, argv, roots=None, pid=0, cid="", budget_ms=0, flags=0, run=None):
    """`command`'s run started in the shell session running on this thread
    and left running, as the boards' `moy_elf.start`: (0, None), or
    (REFUSED, why). `step` serves it, `cancel` ends it."""
    d = _lib()
    if d is None:
        return REFUSED, "no host library"
    args = (_C * max(1, len(argv)))(*[a.encode() for a in argv])
    err = ctypes.create_string_buffer(256)
    code = d.hl_elf_start(path.encode(), len(argv), args, (roots or "").encode() + b"\0",
                          int(pid), (cid or "").encode(), int(budget_ms), int(flags), _run(run),
                          err, len(err))
    if code < 0:
        return REFUSED, err.value.decode("utf-8", "replace")
    return 0, None


def _run(run):
    if run is None:
        return None
    run = bytes(run)
    if len(run) != ctypes.sizeof(_Run):
        raise ValueError("not a run")
    return run


def step(pid, max_ms):
    """MOY_OS_RUNNING (-100) while the command goes on, else its exit status."""
    return _lib().moy_os_command_step(int(pid), int(max_ms) * 1000)


def cancel(pid):
    """The command ended as Ctrl-C ends it: 130."""
    return _lib().moy_os_command_stop(int(pid))


def check(path, flags=0):
    """None when the module at `path` would load here under `flags`
    (UNSIGNED: the consent admits one with no signature), else why not."""
    d = _lib()
    err = ctypes.create_string_buffer(256)
    if d.hl_elf_check(path.encode(), int(flags), err, len(err)) != 0:
        return err.value.decode("utf-8", "replace")
    return None


def service(path, pid, cid="", flags=0, run=None):
    """Start the native service at `path` as process `pid`, admitted under
    `flags` (UNSIGNED), its app calls answered for `run` (as `command`'s):
    None, or why not."""
    d = _lib()
    err = ctypes.create_string_buffer(256)
    if d.hl_elf_service(path.encode(), int(pid), (cid or "").encode(), int(flags), _run(run),
                        err, len(err)) != 0:
        return err.value.decode("utf-8", "replace")
    return None


def reap():
    """[(pid, exit status)] of the services that ended, by themselves or
    killed by the watchdog (moy_os_reap)."""
    d = _lib()
    pids = (_U32 * 8)()
    codes = (ctypes.c_int32 * 8)()
    n = d.moy_os_reap(pids, codes, 8)
    return [(pids[i], codes[i]) for i in range(n)]


def on_net(fn):
    """fn(pid, hold) when process `pid` opens its first socket (hold 1) and
    at its end (0), on the thread that serves its session, as the boards'
    `moy_elf.on_net`; None: nothing holds the network."""
    d = _lib()
    _NET[0] = None if fn is None else _NET_FN(lambda _ctx, pid, hold: fn(int(pid), int(hold)))
    d.moy_os_set_net(_NET[0] if fn is not None else ctypes.cast(None, _NET_FN), None)


def late():
    """The processes left running at their ends whose last thread has gone,
    ended (moy_os_late), as a board's frame does; how many still run on."""
    return _lib().moy_os_late()


def stop(pid):
    return _lib().moy_os_stop(int(pid))


def services_end():
    """Every service stopped (moy_os.h, a soft reset's): how many."""
    return _lib().moy_os_services_end()


def info(pid):
    out = Info()
    if _lib().moy_os_info(int(pid), ctypes.byref(out)) != 0:
        return None
    return {f: getattr(out, f) for f, _t in Info._fields_}


def stats():
    out = Stats()
    _lib().moy_os_stats(ctypes.byref(out))
    return {f: getattr(out, f) for f, _t in Stats._fields_}


def unsaved():
    return _lib().moy_os_unsaved()


ENDED = -4              # moy_os.h's MOY_OS_ENDED
FRAME_SENT, FRAME_SHOWN = 1, 2


def game(path, pid, cid="", flags=0, w=0, h=0, run=None, depth=1, data=None, dir=None,
         writable=None, snd=0):
    """Start the native game at `path` as process `pid` (its Player run's),
    its screen `w` x `h` pixels of `depth` bytes (palette indices, an app's
    RGB565, or MIXED's either a frame), `data` the bytes its moy_game_data
    reads, `dir` its cart's folder and `writable` its "writable" entries
    NUL-joined (its files), `snd` the host speaker's stream its snd writes
    (audio_binding's snd_open id, 0 none), as the boards' `moy_elf.game`:
    None, or why not."""
    d = _lib()
    err = ctypes.create_string_buffer(256)
    blob = bytes(data) if data else None
    wr = bytes(writable) if writable else None
    sink = _snd_sink() if snd else None
    if d.hl_elf_game(path.encode(), int(pid), (cid or "").encode(), int(flags), int(w), int(h),
                     int(depth), _run(run), blob, len(blob) if blob else 0,
                     dir.encode() if dir else None, wr, len(wr) if wr else 0,
                     sink, int(snd) if sink else 0, err, len(err)) != 0:
        return err.value.decode("utf-8", "replace")
    return None


def game_sound(pid, out):
    """The audio verbs game `pid` queued since the last ask, SOUND_ROW int32
    each into the array('i') `out` (moy_os_game_sound): how many."""
    return _lib().moy_os_game_sound(int(pid), out.buffer_info()[0], len(out) // SOUND_ROW)


def _snd_sink():
    """The host speaker's render-ahead streams, the audio library's
    moy_audio_snd (runtime/host/audio_binding.py), or None."""
    try:
        from . import audio_binding
        d = getattr(audio_binding.get(), "_d", None)
    except Exception:  # noqa: BLE001 -- no compiler: no stream
        return None
    return ctypes.cast(d.moy_audio_snd, ctypes.c_void_p).value if d is not None else None


def game_snd(pid, s):
    """Game `pid`'s snd into the host speaker's stream `s` (audio_binding's
    snd_open id, which the caller opened), or with `s` 0 nowhere
    (moy_os_game_snd): 0, or -1."""
    sink = _snd_sink() if s else None
    return _lib().moy_os_game_snd(int(pid), sink, int(s) if sink else 0)


def game_pmem(pid, out):
    """1 where game `pid`'s pmem moved since the last ask, its 256 cells into
    the array('i') `out`; 0 where not, -1 for no such game and for one that
    has left no image, `out` as it was."""
    if len(out) < 256:
        raise ValueError("pmem holds 256 cells")
    return _lib().moy_os_game_pmem(int(pid), out.buffer_info()[0])


def frame(pid, held, pressed, ms, max_us, words=None):
    """moy_os_game_frame: a mask of FRAME_SENT and FRAME_SHOWN, ENDED, or -1.
    `words`, an array('i'), the frame's input words (moy_os.h's
    MOY_OS_FRAME_IN_*)."""
    if words is None:
        return _lib().moy_os_game_frame(int(pid), int(held), int(pressed), int(ms),
                                        int(max_us), None, 0)
    addr = words.buffer_info()[0]
    return _lib().moy_os_game_frame(int(pid), int(held), int(pressed), int(ms), int(max_us),
                                    addr, len(words))


def serve(pid, max_us):
    """moy_os_game_serve: the frame call posting no message."""
    return _lib().moy_os_game_serve(int(pid), int(max_us))


def screen(pid):
    """Game `pid`'s frame as a writable view of its bytes, held for the
    game's life (moy_os_game_screen), or None."""
    w, h, depth = _I(), _I(), _I()
    addr = _lib().moy_os_game_screen(int(pid), ctypes.byref(w), ctypes.byref(h),
                                     ctypes.byref(depth))
    if not addr:
        return None
    n = w.value * h.value * depth.value
    return memoryview((ctypes.c_uint8 * n).from_address(addr)).cast("B")


def _addr(buf):
    """The address of a writable buffer's bytes, no copy."""
    if isinstance(buf, ctypes.Array):
        return ctypes.addressof(buf)
    mv = memoryview(buf).cast("B")
    return ctypes.addressof((ctypes.c_uint8 * len(mv)).from_buffer(mv))


def wire(pid, canvas, stride, wire64, swapped):
    """moy_screen_slot_wire: the frame game `pid`'s screen holds written into
    `canvas` (RGB565 words, `stride` a row) in the wire order; False with
    none."""
    w, h, depth = _I(), _I(), _I()
    lib = _lib()
    if lib.moy_screen_slot_size(int(pid), ctypes.byref(w), ctypes.byref(h),
                                ctypes.byref(depth)) != 0:
        return False
    n = len(memoryview(canvas).cast("B")) // 2 if not isinstance(canvas, ctypes.Array) \
        else ctypes.sizeof(canvas) // 2
    if int(stride) < w.value or n < int(stride) * (h.value - 1) + w.value:
        return False
    keep = memoryview(wire64).cast("B")
    pal = (ctypes.c_uint8 * len(keep)).from_buffer_copy(keep)
    return lib.moy_screen_slot_wire(int(pid), _addr(canvas), int(stride),
                                    ctypes.addressof(pal), 1 if swapped else 0) == 0


def lut(pid, out, wire64, swapped):
    """moy_screen_slot_lut: the 256 wire colours of the frame game `pid`'s
    screen holds into `out` (an array('H') of 256), its kind; -1 for none."""
    pal = (ctypes.c_uint8 * 128).from_buffer_copy(memoryview(wire64).cast("B")[:128])
    k = _lib().moy_screen_slot_lut(int(pid), _addr(out), ctypes.addressof(pal),
                                   1 if swapped else 0)
    return -1 if k < 0 else k


def game_stop(pid):
    """Game `pid` stopped: its exit status, or -1 for none."""
    return _lib().moy_os_game_stop(int(pid))


def faults():
    """[(pid, name, cause, pc, addr)] of the last native faults, newest first,
    as the boards' `moy_elf.faults` (the host's modules fault the process, so
    none is recorded here)."""
    out = (Fault * 4)()
    n = _lib().moy_os_faults(out, 4)
    return [(f.pid, f.name.decode("utf-8", "replace"), f.cause, f.pc, f.addr)
            for f in out[:n]]
