# Map (grep -n a name to jump there):
#   Tick              the tick model
#   census            the VM-free rule over a cart folder
#   Files             a cart's written files by the C store
#   launch            the Player: launch, bind, open, frame, end, info, lockstep
#   shares            THE SHARES' rows: the lines, the fit check, the kill threshold
#   front_ops         the run in the kernel loop's front, on the host
#   begin             the running set: begin, detach, promote, close, serve, front_pid, spine
#   Stuck             the runaway watch over a Python tick: guest, named, fed
#   Match             the radio link and its lockstep session
#   chrome_panel      the chrome's pieces: panel, toast, banner, strip, menu
"""The kernel's Player (native/moy_play) on CPython, by ctypes: the module
`moy_play` as the boards and the desktop MicroPython import it, name for name
(native/moy_play/modmoy_play.c has the list). A VM's `import moy_play` is the
native module, which always wins over this file; CPython has no such module,
so this is what it finds.

  Tick()           the tick model (native/moy_play/moy_tick.h): start,
                   steady_mode, uncap_mode, note_tick, plan, cycle, fits, and
                   its state as attributes
  census(path)     the VM-free rule over a cart folder's catalogue entry, as
                   the store's C reads it (moy_play_vm_free): (runtime,
                   vm_free, why), None when the folder is no cart. Host only.
  image_decode(t)  a `.moyimg` decoded by the C a VM-free run reads its
                   images with (native/moy_store/moy_img.c): (w, h, bytes) or
                   None. Host only; it needs the desktop MicroPython's tree,
                   whose inflater the boards compile.
  Files(cart)      a cart's written files by the C store
                   (native/moy_store/moy_files.c), with files_key,
                   files_path_of, files_folder and files_live: the suites'
                   view of it. Host only.
  module(path, main, chip, format), wasm_head(file), sha(file), retry(err)
                   THE COMPILED CART'S FILES (moy_play.h), as on a board
  begin(name, at), detach(pid), promote(pid), close(pid, why), serve(pid),
  front_pid(), spine(), spine_reset()
                   the running set (moy_play.h, THE RUNNING SET): every run
                   the console holds, the front one, the current process
  shares([board]), share_held(row), kill_below(held), stop_gives()
                   THE SHARES' rows (moy_play.h), as on a board; with
                   share_use(board) (host only) a test stands in for a
                   board's line, which the PSRAM ledger's takes are held to.
  sram([board]), sram_fit(row[, free]), sram_hold(n)
                   THE SRAM BUDGET's lines and its check (moy_play.h), on
                   the line share_use chose; sram_free(n) sets the free
                   bytes the check reads (host only)
  front_back()     the console asks the run in front for its frame
  front_ops(buf, w, h), front_frame, front_end, state_json
                   the kernel loop's half of a run in front (a board's loop
                   calls the C), over a buffer standing in for a compositor.
                   Host only.
  set_down(run), fail(run, say, text)
                   a run the kernel stopped the VM for, refused or raised with
                   its words on it (a board's moy_play_stop.c). Host only.
"""

from __future__ import annotations

import ctypes
import os
import sys
import threading

import host_native
import native_build
from moy_play_face import (
    moy_chrome_list_t as _ChList, moy_front_ops_t as _FrontOps, moy_match_io_t as _Io,
    moy_match_peer_t as _Peer, moy_match_t as _MatchS, moy_match_beam_info_t as _BeamInfo,
    moy_play_module_t as _Module, moy_proc_row_t as _ProcRow, moy_tick_t)

_PLAY = os.path.join(native_build.ROOT, "native", "moy_play")
_SPINE = os.path.join(native_build.ROOT, "native", "moy_spine")
_STORE = os.path.join(native_build.ROOT, "native", "moy_store")
_APP = os.path.join(native_build.ROOT, "native", "moy_app")
_INPUT = os.path.join(native_build.ROOT, "native", "moy_input")
_KERNEL = os.path.join(native_build.ROOT, "native", "moy_kernel")
_SHIM = os.path.join(_PLAY, "moy_play_host.c")
_CACHE = os.path.join(native_build.ROOT, ".build", "host_play")    # the parity builds'
_SOURCES = ("moy_play.h", "moy_play_rule.c", "moy_play_scripts.c", "moy_manifest.h", "moy_play_cart.c",
            "moy_sha256.h", "moy_sha256.c", "moy_kmem.h", "moy_platform.h", "moy_shares.c", "moy_rt.h", "moy_rt.c",
            "moy_tick.h", "moy_tick.c",
            "moy_cat.h", "moy_cat.c", "moy_load.h", "moy_arena.h", "moy_json.h",
            "moy_json.c", "moy_vol.h", "moy_vol.c", "moy_fs.h", "moy_fs.c",
            "moy_store_host.c",
            # native/moy_app's table, which a compiled app's verdict reads its
            # imports through, as on a board
            "moy_app.h", "moy_app_rows.h", "moy_app_wasm_rows.h", "moy_app_lua_rows.h", "moy_app.c", "moy_app_wasm.h", "moy_app_wasm.c",
            "moy_htab.h", "moy_htab.c", "moy_settings.h", "moy_settings.c",
            "moy_route.h", "moy_route.c", "moy_ledger.h", "moy_ledger.c",
            "moy_input.h", "moy_tpad.h", "moy_ufiles.h", "moy_game_in.h", "moy_game_in.c")
_LIB = [None]

# This module's shares of the host's one library (runtime/host/host_native.py): the
# Player's host half, a cart's written files, and -- where the desktop
# MicroPython's tree has the inflater -- the C image decoder.
PART = native_build.Part("play", _SOURCES, (_PLAY, os.path.join(_PLAY, "libmoy"), _SPINE, _STORE, _APP, _INPUT, _KERNEL),
                         shim=_SHIM)
FILES_PART = native_build.Part("files", ("moy_files.h", "moy_files.c", "moy_vol.h", "moy_vol.c"),
                               (_STORE,), shim=os.path.join(_STORE, "moy_store_host.c"))
_MPY_UZLIB = os.path.join(native_build.ROOT, ".build", "unix_micropython", "micropython",
                          "lib", "uzlib")
IMG_PART = native_build.Part(
    "img", ("moy_img.h", "moy_img.c", "moy_json.h", "moy_json.c", "uzlib.h",
            "uzlib_conf.h", "tinflate.c", "header.c", "adler32.c", "crc32.c"),
    (_STORE, _SPINE, _MPY_UZLIB), shim=os.path.join(_STORE, "moy_img_host.c"))

MAX_CATCHUP = 4
MAX_DIV = 4
EPS = 0.02
STEADY_S = 2.0
FREE_S = 0.25
LATE_CYCLE = 3
VERY_LATE = 0.8
STALL = 4
PROBE_K = 2
PROBE_LATE = 16
PROBE_BACK = 32
PROBE_MAX = 64
PROBE_DROP = 0.2
ALPHA = 0.125

_B, _U8, _U16, _U32 = ctypes.c_bool, ctypes.c_uint8, ctypes.c_uint16, ctypes.c_uint32
_R = None                               # the model's real: moy_tick_real_t


def _tick_type(real):
    """moy_tick_t with the model's real (moy_tick_real_t) as `real`: the
    console's float, or the parity build's double."""
    if real is ctypes.c_float:
        return moy_tick_t
    return type("moy_tick_t_" + real.__name__, (ctypes.Structure,), {"_fields_": [
        (n, real if t is ctypes.c_float else t) for n, t in moy_tick_t._fields_]})


def build(verbose=False, real="float"):
    """The host library; `real` "double" is the parity build, whose tick
    model runs in double precision to be held to a double reference."""
    if real == "float":
        return host_native.build(verbose)
    # A library of its own: it exists to differ from the console's.
    import moy_mem
    return native_build.build_parts("moy_play_" + real, [PART, moy_mem.PART], _CACHE,
                                    cflags=native_build.BASE_CFLAGS + ["-DMOY_TICK_REAL=" + real],
                                    verbose=verbose)


def _lib(real="float"):
    key = 0 if real == "float" else 1
    while len(_LIB) <= key:
        _LIB.append(None)
    if _LIB[key] is None:
        path = build(real=real)
        if path is None:
            raise ImportError("moy_play: no C compiler for the host build")
        d = ctypes.CDLL(path)
        R = ctypes.c_float if real == "float" else ctypes.c_double
        d.tick_type = _tick_type(R)
        P = ctypes.POINTER(d.tick_type)
        for name, args, res in (
                ("moy_play_host_runtimes", [ctypes.c_int, ctypes.c_int], None),
                ("hl_play_rows", [ctypes.c_int], None),
                ("moy_play_census", [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t],
                 ctypes.c_int),
                ("moy_play_census_as", [ctypes.c_char_p, ctypes.c_uint32, ctypes.c_char_p,
                                        ctypes.c_size_t], ctypes.c_int),
                ("moy_play_tick_size", [], ctypes.c_size_t),
                ("moy_tick_start", [P, ctypes.c_int, _B], None),
                ("moy_tick_mode", [P, _B, _B], None),
                ("moy_tick_plan", [P, R, ctypes.POINTER(_U8)], _B),
                ("moy_tick_note", [P, R], None),
                ("moy_tick_cycle", [P, ctypes.c_int], R),
                ("moy_tick_fits", [P, ctypes.c_int], _B),
                ("moy_share_use", [ctypes.c_char_p], ctypes.c_int),
                ("moy_share_row", [ctypes.c_char_p, _U8], _U32),
                ("moy_share_held", [_U8], _U32),
                ("moy_share_kill_below", [_U32], _U32),
                ("moy_sram_floor", [ctypes.c_char_p], _U32),
                ("moy_sram_row", [ctypes.c_char_p, _U8], _U32),
                ("moy_sram_fit", [_U8, _U32], ctypes.c_int),
                ("moy_sram_spent", [_U8, _U32], _U32),
                ("moy_sram_words", [ctypes.c_char_p] * 3 + [ctypes.c_bool, ctypes.c_char_p,
                 ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t], None),
                ("moy_play_title", [], ctypes.c_char_p),
                ("moy_sram_free", [], _U32),
                ("moy_play_stop_fit", [ctypes.c_uint64] * 6 + [_B], _U8),
                ("moy_play_cart_module", [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t,
                                     ctypes.c_char_p, ctypes.c_char_p,
                                     ctypes.POINTER(_Module)], _B),
                ("moy_play_head", [ctypes.c_char_p, ctypes.POINTER(ctypes.c_void_p),
                                   ctypes.POINTER(ctypes.c_size_t)], ctypes.c_int),
                ("moy_play_direct", [ctypes.c_char_p], _B),
                ("moy_play_sha", [ctypes.c_char_p, ctypes.c_char_p], ctypes.c_int),
                ("moy_play_retry", [ctypes.c_char_p], ctypes.c_int)):
            f = getattr(d, name)
            f.argtypes = args
            f.restype = res
        if d.moy_play_tick_size() != ctypes.sizeof(d.tick_type):
            raise ImportError("moy_play: moy_tick_t's layout is not this file's")
        _LIB[key] = d
    return _LIB[key]


class Tick:
    """The tick model, one per run (moy_tick.h). `real` "double" is the
    parity build's (tests only)."""

    __slots__ = ("_d", "_t", "_n")

    def __init__(self, real="float"):
        d = self._d = _lib(real)
        self._t = d.tick_type()
        self._n = _U8()
        d.moy_tick_start(ctypes.byref(self._t), 30, True)
        self._t.rate = 0
        self._t.period = 0.0
        self._t.tick_ms = 0

    def start(self, rate, steady=True):
        """`rate` 60 opts in; anything else is the 30 the console guarantees."""
        self._d.moy_tick_start(ctypes.byref(self._t), 60 if rate == 60 else 30, bool(steady))

    def steady_mode(self, on):
        self._d.moy_tick_mode(ctypes.byref(self._t), bool(on), self._t.uncapped)

    def uncap_mode(self, on):
        self._d.moy_tick_mode(ctypes.byref(self._t), self._t.steady, bool(on))

    def note_tick(self, seconds):
        self._d.moy_tick_note(ctypes.byref(self._t), float(seconds))

    def plan(self, dt):
        return self._d.moy_tick_plan(ctypes.byref(self._t), float(dt), ctypes.byref(self._n))

    def cycle(self, div):
        return self._d.moy_tick_cycle(ctypes.byref(self._t), int(div))

    def fits(self, div):
        return self._d.moy_tick_fits(ctypes.byref(self._t), int(div))

    def __getattr__(self, name):
        return getattr(self._t, name)


def census(path, lua=True, wasm=True, tier=None):
    """(runtime, vm_free, why) of the cart folder at `path` as the Player
    decides it, on an image whose runtime map has the rows named; None when
    the folder is no cart. `tier` ("elf" or "wasm") judges a run of that
    module, as the launch of a cart that names native chips does; a native
    module's run that the kernel's front may take answers why "native"."""
    d = _lib()
    d.moy_play_host_runtimes(int(lua), int(wasm))
    out = ctypes.create_string_buffer(96)
    flags = {"elf": ELF, "wasm": WASM}.get(tier, 0)
    try:
        if flags:
            rc = d.moy_play_census_as(os.path.abspath(path).encode(), flags, out, len(out))
        else:
            rc = d.moy_play_census(os.path.abspath(path).encode(), out, len(out))
        if rc != 0:
            return None
    finally:
        # The rows the question named are put back as the image's own: the
        # Player that runs carts is in this same library (lua_binding).
        d.hl_play_rows(1 if hasattr(d, "hw_runtime") else 0)
    rt, verdict, why = out.value.decode().split(" ", 2)
    return rt, verdict == "free", why


# -- THE SHARES' ROWS (native/moy_play/moy_play.h) ---------------------------

SHARE_PROCS, SHARE_MEDIA, SHARE_RINGS, SHARE_ELF, SHARE_LANES = range(5)
SHARE_ROWS = 5
_ABSENT = 0xFFFFFFFF
_NONE = 0xFFFFFFFE


def _share(v):
    return None if v >= _NONE else v


def shares(board=None):
    """(procs, media, rings, elf, lanes) in bytes for `board`'s line (None:
    the line in use), None for an absent row; None when there is no line."""
    d = _lib()
    b = board.encode() if board is not None else None
    if d.moy_share_row(b, SHARE_PROCS) == _NONE:
        return None
    return tuple(_share(d.moy_share_row(b, r)) for r in range(SHARE_ROWS))


def share_held(row):
    return _lib().moy_share_held(row)


# -- THE SRAM BUDGET (native/moy_play/moy_play.h) ----------------------------

SRAM_DISPLAY, SRAM_RADIO, SRAM_AUDIO, SRAM_LUA, SRAM_SVCS, SRAM_KERNEL, SRAM_BLE = range(7)
SRAM_ROWS = 7


def sram(board=None):
    """(floor, display, radio, audio, lua, svcs, kernel, ble) in bytes for
    `board`'s line (None: the line in use), None for an absent row; None
    when there is no line."""
    d = _lib()
    b = board.encode() if board is not None else None
    floor = d.moy_sram_floor(b)
    if floor == _NONE:
        return None
    return (floor,) + tuple(_share(d.moy_sram_row(b, r)) for r in range(SRAM_ROWS))


_SRAM_FREE = [None]


def sram_free(n=None):
    """Host only: the internal heap's free bytes `sram_fit` reads (None: the
    host's own, which has none, so every start fits)."""
    _SRAM_FREE[0] = n


def sram_hold(n):
    """A board's lever on its internal heap: the host has none to hold."""
    return 0


def sram_fit(row, free=None):
    """Whether a start of `row`'s owner keeps the floor with `free` bytes of
    the internal heap free (None: the heap's now, `sram_free`'s on the
    host)."""
    d = _lib()
    if free is None:
        free = d.moy_sram_free() if _SRAM_FREE[0] is None else _SRAM_FREE[0]
    return d.moy_sram_fit(row, free) == 0


def sram_words(what, game, help, waits):
    """Host only: the notice of a start refused for memory, (summary, body)
    (moy_sram_words)."""
    s, b = ctypes.create_string_buffer(48), ctypes.create_string_buffer(200)
    _lib().moy_sram_words(what.encode(), game.encode() if game else None, help.encode(),
                          bool(waits), s, len(s), b, len(b))
    return s.value.decode(), b.value.decode()


def title():
    """Host only: the title of the run launched last that still lives, ""
    for none (moy_play_title)."""
    return _lib().moy_play_title().decode()


def sram_spent(row, free):
    """Host only: `free` with `row`'s bytes added back, what a start whose
    owner holds them already is asked with (moy_sram_spent)."""
    return _lib().moy_sram_spent(row, free)


def _b(s):
    return None if s is None else s.encode()


def module(path, main, chip, format):  # noqa: A002 -- the C's word
    """(file, interp, size) of the module this console loads for the cart
    in folder `path`, or None when main.wasm is not there (moy_play.h, THE
    COMPILED CART'S FILES)."""
    m = _Module()
    main = _b(main)
    if not _lib().moy_play_cart_module(_b(path), main, len(main or b""), _b(chip), _b(format),
                                  ctypes.byref(m)):
        return None
    return m.module.decode(), bool(m.interp), m.size


_FREE = [None]


def wasm_head(file):
    """main.wasm's bytes to the end of its memory section; OSError without it."""
    p, n = ctypes.c_void_p(), ctypes.c_size_t()
    e = _lib().moy_play_head(_b(file), ctypes.byref(p), ctypes.byref(n))
    if e:
        raise OSError(e, file)
    try:
        return ctypes.string_at(p, n.value)
    finally:
        if _FREE[0] is None:
            free = ctypes.CDLL(None).free
            free.argtypes = [ctypes.c_void_p]
            _FREE[0] = free
        _FREE[0](p)


def direct(file):
    """Whether the main.wasm `file` can leave a direct-colour frame: it
    imports moy's blit565 (moy_play_direct)."""
    return bool(_lib().moy_play_direct(_b(file)))


def sha(file):
    """A file's SHA-256 as 64 hex digits; OSError without it."""
    out = ctypes.create_string_buffer(65)
    e = _lib().moy_play_sha(_b(file), out)
    if e:
        raise OSError(e, file)
    return out.value.decode()


_INTERP = (None, "missing", "unsigned", "firmware")


def retry(err):
    """None where the engine's refusal `err` of a cart's module stands, else
    why main.wasm runs on the interpreter instead (moy_play_retry)."""
    return _INTERP[_lib().moy_play_retry(_b(err))]


def stop_gives():
    """What a VM stop gives a compiled cart back: 0, the host has no stop."""
    return 0


def stop_again(run):
    """The stop verdict asked again for `run`, whose load found no room
    (moy_play_stop_again): its word in STOP_WHYS, "stops" or "media" where a
    stop makes the room."""
    d, _ = _play()
    why = _U8(0)
    d.moy_play_stop_again.argtypes = [_U32, ctypes.POINTER(_U8)]
    d.moy_play_stop_again.restype = ctypes.c_int
    _rc(d.moy_play_stop_again(int(run), ctypes.byref(why)))
    return STOP_WHYS[why.value]


def stop_room(fit=None, media=0, beside=0):
    """A board's VM stop for the next launches: `fit` (need, need_block,
    free, largest, what a stop frees), what its verdict reads, `beside` what
    the run takes ahead of its load; None, the host's own absence."""
    d, _ = _play()
    d.hl_play_stop_room.argtypes = [ctypes.POINTER(_U32), _U32, _U32]
    d.hl_play_stop_room.restype = None
    d.hl_play_stop_room(None if fit is None else (_U32 * 5)(*fit), int(media),
                        int(beside))


def kill_below(procs_held):
    """The kill threshold with the running set holding `procs_held` of
    PROCS, or None with no line."""
    return _share(_lib().moy_share_kill_below(procs_held))


def stop_fit(total, block, free, largest, held, media=0, force=False):
    """The stop verdict's fit clauses (moy_play.h's moy_play_stop_fit): its
    word in STOP_WHYS ("fits", "stops", "media" or "big")."""
    return STOP_WHYS[_lib().moy_play_stop_fit(total, block, free, largest, held, media,
                                              bool(force))]


def share_use(board=None):
    """Host only: stand in for `board`'s line (None: the image's own, which
    on the host is no line): the caps the PSRAM ledger holds its takers to
    (runtime/host/moy_mem.py). False for a board no line has."""
    return _lib().moy_share_use(board.encode() if board is not None else None) == 0


_IMG = [None]


def _img_lib():
    if _IMG[0] is None:
        if not os.path.isdir(_MPY_UZLIB):
            raise ImportError("moy_img: no MicroPython tree for its inflater "
                              "(make unix-micropython)")
        path = host_native.build()
        if path is None:
            raise ImportError("moy_img: no C compiler for the host build")
        d = ctypes.CDLL(path)
        d.moy_img_host_decode.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p,
                                          ctypes.c_size_t, ctypes.POINTER(_U32),
                                          ctypes.POINTER(_U32)]
        d.moy_img_host_decode.restype = ctypes.c_int
        _IMG[0] = d
    return _IMG[0]


def image_decode(text, cap=1 << 20):
    """(w, h, bytes) of a `.moyimg`'s text as the C decoder reads it, or None
    when it is not a picture (or holds more than `cap` - 1 pixels)."""
    raw = text.encode() if isinstance(text, str) else bytes(text)
    out = ctypes.create_string_buffer(cap)
    w, h = _U32(), _U32()
    rc = _img_lib().moy_img_host_decode(raw, len(raw), out, cap, ctypes.byref(w),
                                        ctypes.byref(h))
    if rc != 0:
        return None
    return w.value, h.value, out.raw[:w.value * h.value]


_FILES = [None]


def _files_lib():
    if _FILES[0] is None:
        path = host_native.build()
        if path is None:
            raise ImportError("moy_files: no C compiler for the host build")
        d = ctypes.CDLL(path)
        _C, _S, _P = ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p
        for name, args, res in (
                ("moy_files_key", [_C, _S, _C, _S], _S),
                ("moy_files_path_of", [_C, _S, _C, _S], ctypes.c_int),
                ("moy_files_folder", [_C, _C, _S], ctypes.c_int),
                ("moy_files_open", [_C], _P),
                ("moy_files_close", [_P], None),
                ("moy_files_where", [_P, _C, _S, _C, _S], ctypes.c_int),
                ("moy_files_write", [_P, _C, _S, _C, _U32], ctypes.c_int32),
                ("moy_files_write_begin", [_P, _C, _S, _C, _S], ctypes.c_int32),
                ("moy_files_write_bytes", [_C, _C, _U32], ctypes.c_int32),
                ("moy_files_write_end", [_P, _C, _S, ctypes.c_int32], ctypes.c_int32),
                ("moy_vol_gate_enter", [_C], ctypes.c_int),
                ("moy_vol_gate_leave", [ctypes.c_int], None),
                ("moy_files_erase", [_P, _C, _S], ctypes.c_int32),
                ("moy_files_name", [_P, _C, _S, _U32, _C, _U32], ctypes.c_int32),
                ("moy_files_read", [_P, _C, _U32, _C, _U32], ctypes.c_int32),
                ("moy_files_read_written", [_P, _C, _S, _U32, _C, _U32], ctypes.c_int32),
                ("moy_files_mount", [_C, _C, _C], ctypes.c_int),
                ("moy_files_mounts_take", [_C, _C, _S], _S),
                ("moy_store_host_live", [], ctypes.c_long)):
            f = getattr(d, name)
            f.argtypes = args
            f.restype = res
        _FILES[0] = d
    return _FILES[0]


def files_key(path):
    """The key a written path (bytes) is kept under, by the C
    (native/moy_store/moy_files.c). Host only."""
    out = ctypes.create_string_buffer(3 * len(path) + 2)
    n = _files_lib().moy_files_key(path, len(path), out, len(out))
    return out.value.decode() if n else None


def files_path_of(name):
    """A key back to its path (bytes), or None. Host only."""
    raw = name.encode()
    out = ctypes.create_string_buffer(len(raw) + 1)
    n = _files_lib().moy_files_path_of(raw, len(raw), out, len(out))
    return None if n < 0 else out.raw[:n]


def files_folder(cart_path):
    """The folder the cart at `cart_path` keeps its written files in. Host only."""
    out = ctypes.create_string_buffer(1024)
    if _files_lib().moy_files_folder(cart_path.encode(), out, len(out)) != 0:
        return None
    return out.value.decode()


class Files:
    """A cart's written files by the C store (moy_files.h): where, read,
    write, erase, name, and `shipped`, a read of the cart's own folder. Host
    only."""

    def __init__(self, cart_path):
        self._d = d = _files_lib()
        self._f = d.moy_files_open(cart_path.encode())
        if not self._f:
            raise MemoryError("moy_files_open")

    def where(self, path):
        out = ctypes.create_string_buffer(1024)
        if not self._d.moy_files_where(self._f, path, len(path), out, len(out)):
            return None
        return out.value.decode()

    def read(self, path, offset, n):
        """Bytes, with `n` 0 how many remain, None with no written copy."""
        out = ctypes.create_string_buffer(max(n, 1))
        r = self._d.moy_files_read_written(self._f, path, len(path), offset, out, n)
        if r < 0:
            return None
        return r if n == 0 else out.raw[:r]

    def shipped(self, name, offset, n):
        """read on `name` in the cart's own folder: bytes, or with `n` 0 how
        many remain."""
        out = ctypes.create_string_buffer(max(n, 1))
        r = self._d.moy_files_read(self._f, name.encode(), offset, out, n)
        return r if n == 0 else out.raw[:r]

    def write(self, path, data):
        return self._d.moy_files_write(self._f, path, len(path), bytes(data), len(data))

    def write_begin(self, path):
        """The first of a write's three steps (moy_files.h): its answer and
        the staging file's path."""
        part = ctypes.create_string_buffer(1024)
        r = self._d.moy_files_write_begin(self._f, path, len(path), part, len(part))
        return r, part.value

    def write_bytes(self, part, data):
        """The write's work on the medium, as a task off the session's does
        it: under the store's lock for its volume."""
        gate = self._d.moy_vol_gate_enter(part)
        try:
            return self._d.moy_files_write_bytes(part, bytes(data), len(data))
        finally:
            self._d.moy_vol_gate_leave(gate)

    def write_end(self, path, wrote):
        return self._d.moy_files_write_end(self._f, path, len(path), wrote)

    def erase(self, path):
        return self._d.moy_files_erase(self._f, path, len(path))

    def name(self, prefix, index):
        out = ctypes.create_string_buffer(512)
        n = self._d.moy_files_name(self._f, prefix, len(prefix), index, out, len(out))
        return None if n < 0 else out.raw[:n]

    def close(self):
        if self._f:
            self._d.moy_files_close(self._f)
            self._f = None


def files_live():
    """The bytes the host's C store holds now, for every store user in the one
    library: a closed session gives back what it took."""
    return _files_lib().moy_store_host_live()


# -- the Player (native/moy_play/moy_play.h), name for name with modmoy_play.c --
#
# In the host's one library (runtime/host/host_native.py), beside moycore_lua.c, as
# on a board: a run's frame is the Lua run's. The handle is an int; a bad one
# is RuntimeError("moy_play: ..."), as the module raises.

QUIT, VIEW = 1, 2
END_QUIT, END_MENU, END_CRASH, END_LINK, END_SERIAL = range(1, 6)
_WHAT = ("ok", "stale run", "full", "no memory", "no such cart",
         "runtime not in this image", "newer", "does not fit", "raised", "ended",
         "needs the VM")
_WHY = ("free", "broken", "runtime", "absent", "type", "permission", "import", "native")


def _play():
    import lua_binding                  # type: ignore[no-redef]
    d = lua_binding.play_lib()
    if d is None:
        raise RuntimeError("moy_play: no host Player (a C compiler builds it)")
    return d, lua_binding


def _rc(rc):
    if rc != 0:
        raise RuntimeError("moy_play: %s" % (_WHAT[rc] if 0 <= rc < len(_WHAT) else "?"))


# The stop verdict's words (moy_play.h's MOY_PLAY_STOPS and KEEP_*), in order.
STOP_WHYS = ("stops", "rule", "lever", "fits", "place", "lease", "ota", "front", "big", "media")
# launch()'s flags beyond `paced` (moy_play.h).
HOME = 2
UNSIGNED = 4
WASM = 8
ELF = 16


def launch(path, paced, flags=0, main=None):
    d, _ = _play()
    run = _U32(0)
    _rc(d.hl_play_launch(str(path).encode(), main.encode() if main else None,
                         (1 if paced else 0) | int(flags), ctypes.byref(run)))
    return run.value


def bind(run, inp, audio, tick):
    """The run's input table (an InputTable: its C table), its audio
    session's handle and the Tick a paced run notes into (None: unpaced)."""
    d, _ = _play()
    t = getattr(inp, "_t", None)
    if not t:
        raise TypeError("bind: not an input table")
    tp = None if tick is None else ctypes.cast(ctypes.byref(tick._t), ctypes.c_void_p)
    _rc(d.hl_play_bind(int(run), t, int(audio or 0), tp))
    _BOUND[:] = [inp, tick]


_BOUND = []


def open(run):  # noqa: A001 -- the module's verb
    d, _ = _play()
    _rc(d.hl_play_open(int(run)))


_CONTACTS = []


_ADVANCED = [None]      # the match that advanced last: the frame run next is its tick


def frame(run, ticks, dt, render, x, y, touch, face=0, room=None, rows=None, n=0):
    """The run's frame (moy_play_frame); a match's tick with the match the
    kernel's while it runs, as it is on a board, and what its pages told
    given to it."""
    m, _ADVANCED[0] = _ADVANCED[0], None
    d, _ = _play()
    d.moy_match_kernel.restype = ctypes.c_void_p
    if m is None or d.moy_match_kernel() or not getattr(_BOUND and _BOUND[0], "netplay_live", False):
        # none, a test's own is the kernel's, or another console's run took that tick
        return _frame(run, ticks, dt, render, x, y, touch, face, room, rows, n)
    d.moy_match_kernel_use.argtypes = [ctypes.c_void_p]
    d.moy_match_kernel_use(m._p)
    try:
        return _frame(run, ticks, dt, render, x, y, touch, face, room, rows, n)
    finally:
        d.moy_match_kernel_use(None)
        told = (_I32 * 2)()
        if d.moycore_lua_tree(told):
            m.tree(told[0], told[1])


def _frame(run, ticks, dt, render, x, y, touch, face, room, rows, n):
    d, lb = _play()
    out = _U32(0)
    if rows is not None:
        from moy_input_face import moy_input_contact_t, CONTACTS
        if not _CONTACTS:
            _CONTACTS.append((moy_input_contact_t * CONTACTS)())
        c = _CONTACTS[0]
        if n < 0 or n > CONTACTS or n > len(rows):
            raise ValueError("frame: n")
        for i in range(n):
            r = rows[i]
            k = c[i]
            k.x, k.y, k.id, k.flags = r[0], r[1], r[2], r[3]
        d.hl_play_contacts(int(run), c, int(n))
    rx, ry, rw, rh = room if room is not None else (0, 0, 0, 0)
    rc = d.hl_play_frame(int(run), int(ticks), float(dt), 1 if render else 0,
                         int(x), int(y), int(touch), int(face),
                         int(rx), int(ry), int(rw), int(rh), ctypes.byref(out))
    if rc == 8:                             # MOY_PLAY_RAISED: the cart's own text
        i = lb.PlayInfo()
        d.hl_play_info(int(run), ctypes.byref(i))
        raise RuntimeError(i.error.decode("utf-8", "replace"))
    _rc(rc)
    return out.value


def end(run, why=END_QUIT):
    d, _ = _play()
    d.hl_play_end(int(run), int(why))
    del _BOUND[:]


def hold(run, ms):
    """A pause of `ms` the run's clock skips (the pause menu); a stale handle
    is a no-op."""
    d, _ = _play()
    f = d.moy_play_hold
    f.argtypes = [_U32, _U32]
    f.restype = ctypes.c_int
    f(int(run), int(ms) & 0xFFFFFFFF)


def lockstep(run):
    """1 the frame simulates, 0 it stalls or waits, None: no match. The host
    has no kernel link, so a host run is always solo."""
    d, _ = _play()
    f = d.moy_play_lockstep
    f.argtypes = [_U32, _U32, ctypes.POINTER(_U8)]
    f.restype = _B
    t = _U8(0)
    import time
    if not f(int(run), int(time.monotonic() * 1000) & 0xFFFFFFFF, ctypes.byref(t)):
        return None
    return t.value


def info(run=None):
    """(runtime, vm_free, why, frames, ticks, upcalls, ended, error, stack_open,
    stack_frame, end_why, stop, vm_down, fit, stuck, say), or None for a handle that
    names no run. `stop` is the launch's stop verdict ("stops", or the clause that
    kept the VM: STOP_WHYS); `fit` the verdict's fit check with the VM up
    (need, need_block, free, largest, what a stop frees), None where it reached none;
    `stuck` the runaway watch ended a tick; `say` the panel words a stopped run
    failed under (fail), -1 its error's own."""
    d, lb = _play()
    i = lb.PlayInfo()
    if d.hl_play_info(d.hl_play_last() if run is None else int(run), ctypes.byref(i)) != 0:
        return None
    st = (None if i.stack_open == 0xFFFFFFFF else i.stack_open,
          None if i.stack_frame == 0xFFFFFFFF else i.stack_frame)
    return (i.runtime.decode(), bool(i.vm_free), _WHY[i.why] if i.why < len(_WHY) else "?",
            i.frames, i.ticks, tuple(i.upcalls), bool(i.ended),
            i.error.decode("utf-8", "replace") if i.raised else None) + st + (
                i.end_why, STOP_WHYS[i.stop_why] if i.stop_why < len(STOP_WHYS) else "?",
                bool(i.vm_down), tuple(i.fit) if i.fit[0] else None, bool(i.stuck),
                i.say)


def watch(ms):
    """The runaway watch's budget for the next launch's ticks, in ms; 0
    restores its slots' rule (moy_play.h)."""
    d, _ = _play()
    d.moy_play_watch_budget.argtypes = [_U32]
    d.moy_play_watch_budget.restype = None
    d.moy_play_watch_budget(int(ms))


def watch_open():
    """moy_play_watch_open: a compiled cart's `_layout` and `_init` start
    their one tick under the watch."""
    d, _ = _play()
    d.moy_play_watch_open.restype = None
    d.moy_play_watch_open()


def watch_open_ms():
    """moy_play_watch_open_ms: the budget a start runs under, in ms."""
    d, _ = _play()
    d.moy_play_watch_open_ms.restype = _U32
    return int(d.moy_play_watch_open_ms())


def watch_shut():
    """moy_play_watch_shut: the stuck words where the watcher ended them,
    else None."""
    d, _ = _play()
    buf = ctypes.create_string_buffer(160)
    d.moy_play_watch_shut.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
    d.moy_play_watch_shut.restype = ctypes.c_bool
    return buf.value.decode() if d.moy_play_watch_shut(buf, len(buf)) else None


def current():
    """The run launched last while it is live, or 0."""
    d, _ = _play()
    d.moy_play_current.restype = _U32
    return int(d.moy_play_current())


# THE RUNNING SET (moy_play.h): every run the console holds, its front and
# the current process derived from them. Bound once: the shell's frame serves
# a background run through it every frame.
AT_FRONT, AT_BACK, AT_OWN = 0, 1, 2
_SET = [None]


def _set():
    d = _SET[0]
    if d is None:
        d = _lib()
        for name, args, res in (
                ("moy_play_begin", [ctypes.c_char_p, ctypes.c_uint8, ctypes.POINTER(_U32)],
                 ctypes.c_int),
                ("moy_play_detach", [_U32], ctypes.c_int),
                ("moy_play_promote", [_U32], ctypes.c_int),
                ("moy_play_close", [_U32, ctypes.c_char_p], ctypes.c_int),
                ("moy_play_serve", [_U32], _U32),
                ("moy_play_front_pid", [], _U32),
                ("moy_play_ticking", [_U32], None),
                ("moy_play_host_named", [ctypes.POINTER(_U32)], ctypes.c_char_p),
                ("moy_play_set_at", [_U32, ctypes.POINTER(_U32), ctypes.POINTER(ctypes.c_uint8)],
                 _B),
                ("moy_play_set_reset", [], None)):
            fn = getattr(d, name)
            fn.argtypes = args
            fn.restype = res
        _SET[0] = d
    return d


def begin(name, at=AT_FRONT):
    """A run starts: its pid, placed `at` (moy_play_begin)."""
    pid = _U32(0)
    _set().moy_play_begin(str(name).encode("utf-8", "replace"), int(at), ctypes.byref(pid))
    return pid.value


def detach(pid):
    return _set().moy_play_detach(int(pid)) == 0


def promote(pid):
    return _set().moy_play_promote(int(pid)) == 0


def close(pid, why="exit"):
    return _set().moy_play_close(int(pid), str(why).encode()) == 0


def serve(pid):
    return int(_set().moy_play_serve(int(pid)))


class Stuck(BaseException):
    """What the runaway watch stops a Python run with (moy_play.h, A PYTHON
    RUN IS A GUEST): no Exception, so a cart's own handlers let it by."""


_RAISE = ctypes.pythonapi.PyThreadState_SetAsyncExc
_RAISE.argtypes = [ctypes.c_ulong, ctypes.c_void_p]     # a class by its address
_GUEST = [0, False, False]  # the thread being watched, whether it was stopped, whether it may be


def _debugged(tid):
    """Whether a debugger holds thread `tid` (a prompt, a breakpoint)."""
    f = sys._current_frames().get(tid)
    while f is not None:
        if f.f_globals.get("__name__") in ("pdb", "bdb"):
            return True
        f = f.f_back
    return False


def _guest_stop(stage):
    """The watcher's thread: the exception, raised at the run's next
    bytecode; again as the second stage, CPython having no abort."""
    if stage == 0:
        return False
    if _GUEST[2] and not _debugged(_GUEST[0]):
        _GUEST[1] = True
        _RAISE(_GUEST[0], id(Stuck))
    return True


def _guest_end(d):
    """The watched call is over, and nothing is raised for it any more: past
    the C's end (it waits for a stop under way) one still pending is taken
    here. Never dropped by raising None: CPython 3.11 clears its pending mark
    only where it raises one, and with the mark left on, a traced call spins
    at its first instruction for good."""
    try:
        _GUEST[2] = False
        d.moy_play_watch_guest_end()
        if _GUEST[1]:
            for _ in range(8):          # a jump back is where one is raised
                pass
    except Stuck:
        _GUEST[2] = False
        d.moy_play_watch_guest_end()


_GUEST_STOP = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_int)(_guest_stop)


def guest(pid, rate, fn, *args):
    """fn(*args) as one tick of Python run `pid`, which the crash record
    names, under the runaway watch (moy_play_watch_guest): `rate` its frames
    a second (0: unpaced), or -1 its start. Raises Stuck where the watch
    ended it. A plain call off the main thread, inside a tick already
    watched, and while a debugger traces this one."""
    d = _set()
    d.moy_play_ticking(int(pid))
    if (threading.current_thread() is not threading.main_thread()
            or sys.gettrace() is not None):
        return fn(*args)
    if not d.moy_play_watch_guest.argtypes:
        d.moy_play_watch_guest.argtypes = [ctypes.c_int, type(_GUEST_STOP)]
        d.moy_play_watch_guest.restype = _U32
        d.moy_play_watch_guest_end.restype = ctypes.c_int
    budget = d.moy_play_watch_guest(int(rate), _GUEST_STOP)
    if not budget:
        return fn(*args)
    try:
        try:
            _GUEST[:] = threading.get_ident(), False, True
            return fn(*args)
        finally:
            _guest_end(d)
    except Stuck as exc:
        _guest_end(d)                   # raised on the way into the end
        exc.args = (_say("moy_chrome_stuck_text", budget),)
        raise


def named():
    """The host's crash record: (id, pid) of the run it names, ("", 0) none."""
    pid = _U32(0)
    return _set().moy_play_host_named(ctypes.byref(pid)).decode(), pid.value


def fed():
    """How often the run path fed the task watchdog."""
    d = _set()
    d.moy_play_host_fed.restype = _U32
    return int(d.moy_play_host_fed())


def front_pid():
    return int(_set().moy_play_front_pid())


def spine():
    """((pid, place), ...) oldest first."""
    d = _set()
    pid, at = _U32(0), ctypes.c_uint8(0)
    out, i = [], 0
    while d.moy_play_set_at(i, ctypes.byref(pid), ctypes.byref(at)):
        out.append((pid.value, at.value))
        i += 1
    return tuple(out)


def spine_reset():
    _set().moy_play_set_reset()


def cart_start(bit):
    """The input table's bit a cart's start reads, -1 none (moy_play.h)."""
    d, _ = _play()
    d.moy_play_cart_start.argtypes = [ctypes.c_int]
    d.moy_play_cart_start.restype = None
    d.moy_play_cart_start(int(bit))


def cart_mask(bits, buttons):
    """The input table's `bits` as a cart with "buttons" mask `buttons` reads
    them (moy_play_cart_mask): for the host's tests."""
    d, _ = _play()
    d.moy_play_cart_mask.argtypes = [_U32, ctypes.c_int]
    d.moy_play_cart_mask.restype = _U32
    return d.moy_play_cart_mask(int(bits), int(buttons))


def pmem_off(run):
    """A run whose cart was deleted saves its pmem nowhere (moy_play.h)."""
    d, _ = _play()
    d.moy_play_pmem_off.argtypes = [_U32]
    d.moy_play_pmem_off.restype = ctypes.c_int
    _rc(d.moy_play_pmem_off(int(run)))


def mute(run, on):
    """A run held aside reads no input while `on` (moy_play.h)."""
    d, _ = _play()
    d.moy_play_mute.argtypes = [_U32, ctypes.c_bool]
    d.moy_play_mute.restype = ctypes.c_int
    _rc(d.moy_play_mute(int(run), bool(on)))


def proc_row(run):
    """The run's process row (moy_proc.h): (pid, tier, kind, state, bound,
    grant), or None for a VM run or a stale handle."""
    d, _ = _play()
    d.moy_play_proc.argtypes = [_U32]
    d.moy_play_proc.restype = _U32
    d.moy_proc_get.argtypes = [_U32, ctypes.POINTER(ctypes.POINTER(_ProcRow))]
    d.moy_proc_get.restype = ctypes.c_int
    p = ctypes.POINTER(_ProcRow)()
    if d.moy_proc_get(d.moy_play_proc(int(run)), ctypes.byref(p)) != 0:
        return None
    r = p.contents
    return (r.pid, r.tier, r.kind, r.state, bool(r.engine), r.app.g)


def procs():
    """How many process rows are live (moy_proc.h)."""
    d, _ = _play()
    d.moy_proc_count.restype = _U32
    return int(d.moy_proc_count())


def runs():
    """How many runs are live (moy_play.h: MOY_PLAY_RUNS at once)."""
    d, _ = _play()
    d.moy_play_runs.restype = _U32
    return int(d.moy_play_runs())


def program(run, pid, words, wire, pmem=None):
    """moy_play_program: the run is native game `pid`'s; `words` an
    array('i') of its frame words (None: none), `wire` the console's 64 wire
    colours, `pmem` the pmem.bin it saves to in front (None: none). True when
    it took."""
    d, _ = _play()
    d.moy_play_program.argtypes = [_U32, _U32, ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
                                   ctypes.c_char_p]
    pm = None if pmem is None else str(pmem).encode()
    pal = (ctypes.c_uint16 * 64)(*[int(wire[i]) for i in range(64)])
    if words is None:
        rc = d.moy_play_program(int(run), int(pid), None, 0, pal, pm)
    else:
        arr = (ctypes.c_int32 * len(words))(*[int(v) for v in words])
        rc = d.moy_play_program(int(run), int(pid), arr, len(words), pal, pm)
    return rc == 0


def front(run):
    """moy_play_front: True when the run took the kernel loop's foreground.
    The host has no compositor to give it one; `front_ops` stands a buffer in
    for one, and without it the run is refused (NORT) and the console's frame
    drives it."""
    d, _ = _play()
    d.moy_play_front.argtypes = [_U32]
    return d.moy_play_front(int(run)) == 0


def front_live():
    d, _ = _play()
    d.moy_play_front_live.restype = ctypes.c_bool
    return bool(d.moy_play_front_live())


def front_back():
    """moy_play_front_back: the console asks the run in front for its frame.
    True with a run in front, whose next frame gives it back."""
    d, _ = _play()
    d.moy_play_front_back.restype = ctypes.c_bool
    return bool(d.moy_play_front_back())


# The kernel loop's half of a run in front, on the host (no VM module has
# these: on a board the loop calls them). Host only.

_FRONT_CB = dict(_FrontOps._fields_)
_FCANVAS, _FPRESENT, _FMAP = _FRONT_CB["canvas"], _FRONT_CB["present"], _FRONT_CB["map"]
_FFRAME, _FFENCE = _FRONT_CB["frame"], _FRONT_CB["frame_fence"]
_FVIEW = _FRONT_CB["view"]


_FRONT = []


def front_ops(buf, w, h, presents=None, frames=None, glass=None, view=None, panel=None,
              held=None):
    """Stand a compositor in for the front: the run draws into `buf` (a
    ctypes array of w*h uint16), and each present appends whether the frame
    drew to `presents`. With `frames` (a list) the stand-in shows a compiled
    run's frames from the cart's memory too, as a board's `frame` op does:
    each one shown is copied into a kept buffer, whose bytes are appended to
    `frames`, and every fence appends None. With `glass` -- (fb, gw, gh, ox,
    oy, scale), fb a writable RGB565 buffer -- the game stands at (ox, oy)
    `scale` times on that glass, a finger maps through it as on a board, and
    each present that drew draws the touch pad's changes into fb as a DSI
    board's does (moy_tpad_paint, one buffer). With `view` -- (vw, vh, sy,
    rows), the declared view the bind was made for and the canvas rows the
    glass shows for it -- the stand-in composes that view as the banded
    fold does (moy_play.h's `view` op), a finger mapping into those rows.
    With `panel` -- a compositor with a banded one's run verbs (run_frame,
    run_cover, run_over, flush) over ctypes-able buffers -- the run draws
    into the panel's own buffers, as on the T-Deck, and `buf` is not used.
    With `held` (a list, `frames` given too) it shows a held frame from where
    it lies, as an S3's board does: each appends (its address, whether it has
    a palette), and the end of the board's reading appends None.
    None withdraws."""
    d, _ = _play()
    d.moy_play_front_ops.argtypes = [ctypes.c_void_p]
    if buf is None and panel is None:
        d.moy_play_front_ops(None)
        del _FRONT[:]
        return True

    def at(b):
        return ctypes.addressof(ctypes.c_char.from_buffer(b))

    def canvas(ctx, pw, ph):
        pw[0], ph[0] = w, h
        return ctypes.addressof(buf) if panel is None else at(panel.run_frame(0, 0))

    def cover(ctx):
        return at(panel.run_cover())

    def over(ctx, sure):
        return at(panel.run_over(sure))

    def present(ctx, drew):
        if panel is not None and drew:
            panel.flush()
        if presents is not None:
            presents.append(bool(drew))
        if glass is not None and drew:
            import moy_input            # type: ignore[import-not-found]
            moy_input.tpad_paint(glass[0], glass[1], glass[2], 1)

    sy, rows = (view[2], view[3]) if view is not None else (0, h)

    def map_(ctx, x, y):
        if glass is None:
            return 0 <= x[0] < w and 0 <= y[0] < h
        _fb, _gw, _gh, ox, oy, sc = glass
        gx = int((x[0] - ox) / sc)
        gy = int((y[0] - oy) / sc)
        inside = x[0] >= ox and y[0] >= oy and gx < w and gy < rows
        x[0] = gx
        y[0] = gy + sy
        return inside

    def view_(ctx, vw, vh, psy, prows):
        psy[0], prows[0] = sy, rows
        return (vw, vh) == (view[0], view[1])

    kept = (ctypes.c_uint8 * (2 * w * h))()

    def frame(ctx, px, lut, out):
        if lut:
            return False                # a palette frame: written into the canvas
        ctypes.memmove(kept, px, 2 * w * h)
        frames.append(bytes(kept))
        out[0] = ctypes.addressof(kept)
        return True

    def fence(ctx):
        frames.append(None)

    def frame_held(ctx, px, lut):
        held.append((ctypes.cast(px, ctypes.c_void_p).value, bool(lut)))
        return True

    def held_done(ctx):
        held.append(None)

    cbs = (_FCANVAS(canvas), _FPRESENT(present), _FMAP(map_),
           _FFRAME(frame) if frames is not None else _FFRAME(),
           _FFENCE(fence) if frames is not None else _FFENCE(),
           _FVIEW(view_) if view is not None else _FVIEW(),
           _FRONT_CB["cover"](cover) if panel is not None else _FRONT_CB["cover"](),
           _FRONT_CB["over"](over) if panel is not None else _FRONT_CB["over"](),
           _FRONT_CB["frame_held"](frame_held) if held is not None else _FRONT_CB["frame_held"](),
           _FRONT_CB["held_done"](held_done) if held is not None else _FRONT_CB["held_done"]())
    ops = _FrontOps(cbs[0], cbs[1], cbs[2], None, cbs[3], cbs[4], cbs[5],
                    cover=cbs[6], over=cbs[7], frame_held=cbs[8], held_done=cbs[9])
    _FRONT[:] = [buf, cbs, ops, kept]
    d.moy_play_front_ops(ctypes.byref(ops))
    return True


def wasm_take(take):
    """moycore_wasm_take: which layouts the current compiled run's blits leave
    in its memory (1 blit565's, 2 blit's), as a board's glue asks for them."""
    d, _ = _play()
    d.moycore_wasm_take.argtypes = [ctypes.c_int]
    d.moycore_wasm_take(int(take))


def front_frame(now_ms, dt_us):
    """One kernel loop frame of the run in front: 1 drew, 0 did not, -1 the
    front gave the frame back."""
    d, _ = _play()
    d.moy_play_front_frame.argtypes = [_U32, _U32]
    return d.moy_play_front_frame(int(now_ms) & 0xFFFFFFFF, int(dt_us))


def front_end(why):
    d, _ = _play()
    d.moy_play_front_end.argtypes = [ctypes.c_int]
    d.moy_play_front_end.restype = ctypes.c_bool
    return bool(d.moy_play_front_end(int(why)))


def set_down(run):
    """moy_play_set_down: `run` runs with the VM stopped, as a board's stopped
    run marks it."""
    d, _ = _play()
    d.moy_play_set_down.argtypes = [_U32]
    d.moy_play_set_down.restype = None
    d.moy_play_set_down(int(run))


def fail(run, say, text):
    """moy_play_fail: a run the kernel stopped the VM for that was refused or
    raised, `text` its error under the panel words `say` (-1 the error's
    own), as moy_play_stop.c ends it."""
    d, _ = _play()
    d.moy_play_fail.argtypes = [_U32, ctypes.c_int, ctypes.c_char_p]
    d.moy_play_fail.restype = ctypes.c_int
    return d.moy_play_fail(int(run), int(say), text.encode())


def state_json():
    """The kernel's `state` answer while a run is in front, as text."""
    d, _ = _play()
    out = ctypes.create_string_buffer(1024)
    d.moy_play_state_json.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
    d.moy_play_state_json.restype = ctypes.c_size_t
    n = d.moy_play_state_json(out, len(out))
    return out.raw[:n].decode()


# -- the radio link and its lockstep session (native/moy_play/moy_match.h) -----
#
# `Match(io, name, board, entropy)` is one C instance: the host's tests run two
# consoles in one process, where a board has the kernel's one (its
# `moy_play.Match()` takes no io: native/moy_net's ring is its transport).
# `io` is the transport: send(mac, payload) -> bool, recv() -> (mac, msg) or
# None (raising on a radio error), add_peer(mac), recover() -> bool,
# channel(set) -> the channel, negated when pinned (0: none), say(line).

_M_TAPE = 256
_M_CART = 121
_FILE_HASH = 32                    # moy_match.h MOY_MATCH_FILE_HASH
_START_HASH = 8                    # ...and MOY_MATCH_START_HASH


def _mac_or_none(mac):
    return None if mac is None else bytes(mac)[:6].ljust(6, b"\0")
_M_CFG = 101
_M_FRAME = 250
_M_CHECKS = 4
_M_MSG = 240
_M_PORTS = 8
_M_PORT_DEPTH = 4


_I32, _F32 = ctypes.c_int32, ctypes.c_float


def _port(port):
    port = int(port)
    return port if 0 < port <= 0xFFFF else 0


_IO_CB = dict(_Io._fields_)
_SEND, _RECV, _ADD = _IO_CB["send"], _IO_CB["recv"], _IO_CB["add_peer"]
_RECOVER, _CHANNEL, _SAY = _IO_CB["recover"], _IO_CB["channel"], _IO_CB["say"]
_LAST_RSSI, _QUIET = _IO_CB["last_rssi"], _IO_CB["quiet"]


_MSIGS = (
    ("moy_match_init", [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p,
                        ctypes.c_char_p, _U32], None),
    ("moy_match_start", [ctypes.c_void_p, ctypes.c_char_p], None),
    ("moy_match_set_frame", [ctypes.c_void_p, ctypes.c_uint32], None),
    ("moy_match_stop", [ctypes.c_void_p], None),
    ("moy_match_announce", [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int], None),
    ("moy_match_set_config", [ctypes.c_void_p, ctypes.c_char_p], None),
    ("moy_match_lobby_host", [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p,
                              _U32, _U32, _U32], ctypes.c_int),
    ("moy_match_lobby_join", [ctypes.c_void_p, ctypes.c_char_p, _U32, ctypes.c_char_p,
                              ctypes.c_char_p, _U32, _U8, _U32], ctypes.c_int),
    ("moy_match_lobby_ready", [ctypes.c_void_p, _B], None),
    ("moy_match_lobby_file", [ctypes.c_void_p, ctypes.c_char_p, _U32, ctypes.c_char_p, _U32],
     None),
    ("moy_match_lobby_has", [ctypes.c_void_p, _B], None),
    ("moy_match_lobby_start", [ctypes.c_void_p, _U32, _B, _U32], ctypes.c_int),
    ("moy_match_lobby_back", [ctypes.c_void_p], None),
    ("moy_match_lobby_leave", [ctypes.c_void_p, ctypes.c_uint8], None),
    ("moy_match_goodbye", [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t], ctypes.c_size_t),
    ("moy_lockstep_pause", [ctypes.c_void_p, _B], None),
    ("moy_match_poll", [ctypes.c_void_p, _U32], ctypes.c_int),
    ("moy_match_drain_input", [ctypes.c_void_p, _U32, ctypes.c_int], ctypes.c_int),
    ("moy_match_end_why", [ctypes.c_void_p, _U8], None),
    ("moy_match_broadcast", [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t], _B),
    ("moy_match_action", [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t], ctypes.c_int),
    ("moy_match_action_why", [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t,
                              ctypes.c_char_p, ctypes.c_size_t], ctypes.c_int),
    ("moy_match_action_file", [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t,
                               ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p], ctypes.c_int),
    ("moy_match_port_open", [ctypes.c_void_p, _U16, ctypes.c_int], ctypes.c_int),
    ("moy_match_port_close", [ctypes.c_void_p, _U16], ctypes.c_int),
    ("moy_match_port_send", [ctypes.c_void_p, _U16, ctypes.c_char_p, ctypes.c_size_t, _U32],
     ctypes.c_int),
    ("moy_match_port_take", [ctypes.c_void_p, _U16, ctypes.c_void_p, ctypes.c_void_p,
                             ctypes.c_size_t], ctypes.c_int),
    ("moy_match_port_drops", [ctypes.c_void_p, _U16], _I32),
    ("moy_match_port_sent", [ctypes.c_void_p, _U16], _I32),
    ("moy_match_port_refused", [ctypes.c_void_p, _U16], _I32),
    ("moy_match_port_waiting", [ctypes.c_void_p, _U16], ctypes.c_int),
    ("moy_match_ports_open", [ctypes.c_void_p], ctypes.c_int),
    ("moy_match_port_gather", [ctypes.c_void_p, _U16, _B], ctypes.c_int),
    ("moy_match_channel_note", [ctypes.c_void_p, _U32, ctypes.c_char_p, ctypes.c_size_t,
                                ctypes.POINTER(ctypes.c_int)], ctypes.c_int),
    ("moy_match_dispatch", [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p,
                            ctypes.c_size_t, _U32], None),
    ("moy_match_dispatch_rssi", [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p,
                                 ctypes.c_size_t, _U32, _B, ctypes.c_int8], None),
    ("moy_lockstep_begin", [ctypes.c_void_p, ctypes.c_int, _U32, _U8, ctypes.c_char_p],
     ctypes.c_int),
    ("moy_lockstep_close", [ctypes.c_void_p], None),
    ("moy_lockstep_pending", [ctypes.c_void_p, _U32], _B),
    ("moy_lockstep_due", [ctypes.c_void_p, _U32], _B),
    ("moy_lockstep_advance", [ctypes.c_void_p, _U16, _U32, _B], ctypes.c_int),
    ("moy_lockstep_hold", [ctypes.c_void_p], ctypes.c_int),
    ("moy_lockstep_choose", [ctypes.c_void_p, ctypes.c_int], None),
    ("moy_lockstep_resend", [ctypes.c_void_p], None),
    ("moy_lockstep_packet", [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, _U32, _B],
     ctypes.c_int),
    ("moy_lockstep_seed_of", [_U32, _I32], _U32),
    ("moy_lockstep_world_due", [ctypes.c_void_p], _B),
    ("moy_lockstep_world", [ctypes.c_void_p, _I32, _U32], None),
    ("moy_lockstep_told", [ctypes.c_void_p, _I32, _U32], _B),
    ("moy_lockstep_tree", [ctypes.c_void_p, _I32, _U32], None),
    ("moy_match_world_check", [ctypes.c_void_p, _B], None),
    ("moy_match_set_rate", [ctypes.c_void_p, ctypes.c_int, _B], None),
    ("moy_lockstep_hz_at", [ctypes.c_void_p, _I32], ctypes.c_int),
    ("moy_lockstep_gate", [ctypes.c_void_p, _U32, _B], _B),
    ("moy_lockstep_ms", [ctypes.c_void_p, _I32], _I32),
    ("moy_lockstep_rate", [ctypes.c_void_p, ctypes.c_int], None),
    ("moy_lockstep_hash", [_U32, ctypes.c_char_p, ctypes.c_size_t], _U32),
    ("moy_lockstep_tps", [ctypes.c_void_p, _U32], _U32),
    ("moy_lockstep_expand", [ctypes.c_void_p, _U32], _I32),
    ("moy_match_size", [], ctypes.c_size_t),
    ("moy_match_offset_s", [], ctypes.c_size_t),
    ("moy_match_beam_send_to", [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p,
                                ctypes.c_uint8, _U32, _U32], ctypes.c_int),
    ("moy_match_beam_room", [ctypes.c_void_p], _U32),
    ("moy_match_beam_fill", [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_uint32],
     ctypes.c_int),
    ("moy_match_beam_listen_from", [ctypes.c_void_p, ctypes.c_char_p, _U32], ctypes.c_int),
    ("moy_match_beam_accept", [ctypes.c_void_p, _U32], ctypes.c_int),
    ("moy_match_beam_refuse", [ctypes.c_void_p, ctypes.c_uint8], ctypes.c_int),
    ("moy_match_beam_held", [ctypes.c_void_p], _U32),
    ("moy_match_beam_take", [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, _U32],
     ctypes.c_size_t),
    ("moy_match_beam_end", [ctypes.c_void_p], None),
    ("moy_match_beam_info", [ctypes.c_void_p, ctypes.c_void_p], _B),
)
_MREADY = [False]


def _mlib():
    d, _ = _play()
    if not _MREADY[0]:
        for name, args, res in _MSIGS:
            f = getattr(d, name)
            f.argtypes = args
            f.restype = res
        if d.moy_match_size() != ctypes.sizeof(_MatchS) \
                or d.moy_match_offset_s() != _MatchS.s.offset:
            raise RuntimeError("moy_play: moy_match_t's layout moved; mirror it here")
        _MREADY[0] = True
    return d


def seed_of(seed, frame):
    """The seed lockstep frame `frame` starts from (moy_lockstep_seed_of)."""
    return _mlib().moy_lockstep_seed_of(int(seed) & 0xFFFFFFFF, int(frame))


_LINK_FIELDS = ("active", "state", "rx", "tx", "drops", "recovers", "session_id",
                "start_tries", "start_len", "inbox_drops", "world_check", "ch", "pinned")


class Match:
    """One link and its session over the C (moy_match.h). Attributes read the
    instance live: the link's (`active`, `state`, `rx`, `tx`, `drops`,
    `recovers`, `error`, `cart`, `mac`, `session_id`, ...) and the session's
    (`live`, `index`, `frame`, `delay`, `waiting`, `dead`, `stalls`, ...)."""

    def __init__(self, io=None, name="", board="", entropy=0):
        if io is None:
            raise RuntimeError("moy_play.Match: the host has no kernel link")
        d = _mlib()
        self._d = d
        self._m = _MatchS()
        self._io_obj = io
        self._io = _Io(_SEND(self._send), _RECV(self._recv), _ADD(self._add),
                       _RECOVER(self._recover), _CHANNEL(self._channel), _SAY(self._say),
                       None, _LAST_RSSI(self._last_rssi), _QUIET(self._quiet))
        self._p = ctypes.cast(ctypes.byref(self._m), ctypes.c_void_p)
        d.moy_match_init(self._p, ctypes.cast(ctypes.byref(self._io), ctypes.c_void_p),
                         str(name).encode(), str(board).encode(),
                         int(entropy) & 0xFFFFFFFF)

    def _quiet(self, _ctx, on):
        fn = getattr(self._io_obj, "quiet", None)
        if fn is not None:
            fn(bool(on))

    def _last_rssi(self, _ctx, out):
        fn = getattr(self._io_obj, "last_rssi", None)
        if fn is None:
            return False
        try:
            v = fn()
        except Exception:  # noqa: BLE001
            return False
        if v is None:
            return False
        out[0] = max(-128, min(127, int(v)))
        return True

    # -- the transport's trampolines --
    def _send(self, _ctx, mac, data, n):
        try:
            ok = self._io_obj.send(bytes(mac[:6]), bytes(data[:n]))
        except Exception:  # noqa: BLE001 -- a radio hiccup is a counted drop
            return -1
        return 0 if ok is not False else -1

    def _recv(self, _ctx, mac, data, cap):
        try:
            got = self._io_obj.recv()
        except Exception:  # noqa: BLE001 -- the documented desynced ring
            return -2
        if got is None:
            return -1
        src, msg = got
        msg = bytes(msg)[:cap]
        for i in range(6):
            mac[i] = src[i]
        for i in range(len(msg)):
            data[i] = msg[i]
        return len(msg)

    def _add(self, _ctx, mac):
        try:
            self._io_obj.add_peer(bytes(mac[:6]))
        except Exception:  # noqa: BLE001 -- already known is fine
            pass
        return 0

    def _recover(self, _ctx):
        rec = getattr(self._io_obj, "recover", None)
        try:
            return 0 if rec is None or rec() is not False else -1
        except Exception:  # noqa: BLE001
            return -1

    def _channel(self, _ctx, set_to):
        ch = getattr(self._io_obj, "channel", None)
        try:
            return 0 if ch is None else int(ch(int(set_to)))
        except Exception:  # noqa: BLE001 -- a radio that cannot say never tunes
            return 0

    def _say(self, _ctx, line):
        say = getattr(self._io_obj, "say", None)
        text = line.decode("utf-8", "replace")
        if say is not None:
            say(text)
        else:
            print(text)

    # -- the instance --
    def __getattr__(self, name):
        m = self.__dict__.get("_m")
        if m is None:
            raise AttributeError(name)
        if name in _LINK_FIELDS:
            return getattr(m, name)
        if name in ("cart", "name", "board", "error", "cfg"):
            return getattr(m, name).decode("utf-8", "replace")
        if name == "mac":
            return bytes(m.mac)
        if name == "lobby_role":
            return m.lobby.role
        if name == "lobby_id":
            return m.lobby.id
        s = m.s
        if name == "config":
            c = s.config.decode("utf-8", "replace")
            return c or None
        if name == "m_ema":
            return s.m_ema if s.has_ema else None
        if name == "peer_margin":
            return None if s.peer_margin == 255 else s.peer_margin
        if name == "step_from":
            return s.step_from if s.step_hz else None
        if name == "next_ms":
            return s.next_ms if s.has_next else None
        if name == "last_sent":
            return s.last_sent if s.has_sent else None
        if name == "tps_ms":
            return s.tps_ms if s.has_tps else None
        if name in ("held", "pressed", "choice"):
            return tuple(getattr(s, name))
        return getattr(s, name)

    def __setattr__(self, name, value):
        if name.startswith("_"):
            object.__setattr__(self, name, value)
            return
        m = self._m
        if name == "state":                 # white box: the tests' setters
            m.state = int(value)
            return
        if name == "cart":
            m.cart = (value or "").encode()[:_M_CART - 1]
            return
        s = m.s
        if name == "m_ema":
            s.has_ema = value is not None
            s.m_ema = 0.0 if value is None else float(value)
        elif name == "next_ms":
            s.has_next = value is not None
            s.next_ms = 0 if value is None else int(value) & 0xFFFFFFFF
        elif name in ("delay", "redundancy", "tick_ms", "frame", "stalls"):
            setattr(s, name, int(value))
        else:
            raise AttributeError(name)

    def arrival(self, f, t):
        """White-box: stamp frame `f`'s first arrival at `t` (the phase controller's ring)."""
        s = self._m.s
        s.arr_f[f & 63] = f
        s.arr_t[f & 63] = int(t) & 0xFFFFFFFF

    def set_frame(self, n):
        """The largest frame this console's link carries (a beam's chunk)."""
        self._d.moy_match_set_frame(self._p, int(n))

    def start(self, mac):
        self._d.moy_match_start(self._p, bytes(mac)[:6].ljust(6, b"\0"))

    def stop(self):
        self._d.moy_match_stop(self._p)

    def announce(self, cart, state):
        self._d.moy_match_announce(self._p, (cart or "").encode(), int(state))

    def set_rate(self, hz, hold=False):
        self._d.moy_match_set_rate(self._p, int(hz), bool(hold))

    def rate(self, hz):
        self._d.moy_lockstep_rate(self._p, int(hz))

    def set_config(self, cfg):
        self._d.moy_match_set_config(self._p, None if cfg is None else cfg.encode())

    def lobby_host(self, title, cart_id, version, size, now):
        return bool(self._d.moy_match_lobby_host(
            self._p, (title or "").encode(), (cart_id or "").encode(),
            int(version) & 0xFFFFFFFF, int(size) & 0xFFFFFFFF, int(now) & 0xFFFFFFFF))

    def lobby_join(self, host_mac, lobby_id, title, cart_id, version, host_ch, now):
        return bool(self._d.moy_match_lobby_join(
            self._p, bytes(host_mac)[:6].ljust(6, b"\0"), int(lobby_id) & 0xFFFFFFFF,
            (title or "").encode(), (cart_id or "").encode(),
            int(version) & 0xFFFFFFFF, int(host_ch) & 0xFF, int(now) & 0xFFFFFFFF))

    def lobby_ready(self, ready):
        self._d.moy_match_lobby_ready(self._p, bool(ready))

    def lobby_file(self, file, size, hash, module):
        self._d.moy_match_lobby_file(self._p, None if file is None else str(file).encode(),
                                     int(size) & 0xFFFFFFFF,
                                     bytes(hash or b"")[:_FILE_HASH].ljust(_FILE_HASH, b"\0"),
                                     int(module) & 0xFFFFFFFF)

    def lobby_has(self, has):
        self._d.moy_match_lobby_has(self._p, bool(has))

    def lobby_start(self, now, seed=None):
        return bool(self._d.moy_match_lobby_start(
            self._p, int(now) & 0xFFFFFFFF, seed is not None,
            0 if seed is None else int(seed) & 0xFFFFFFFF))

    def lobby_back(self):
        self._d.moy_match_lobby_back(self._p)

    def lobby_leave(self, module=False):
        self._d.moy_match_lobby_leave(self._p, 1 if module else 0)

    def goodbye(self):
        buf = ctypes.create_string_buffer(96)
        n = self._d.moy_match_goodbye(self._p, buf, len(buf))
        return buf.raw[:n]

    def lobby_info(self):
        l = self._m.lobby
        if l.role == 0:
            return None
        return (l.role, l.id, bytes(l.host_mac), bytes(l.guest_mac),
                bool(l.has_guest), bool(l.guest_ready), bool(l.joined),
                bool(l.closed), bool(l.full),
                l.host_name.decode("utf-8", "replace"),
                l.guest_name.decode("utf-8", "replace"),
                l.note.decode("utf-8", "replace"),
                l.cart_id.decode("utf-8", "replace"),
                l.cart_version, l.host_ch,
                l.file.decode("utf-8", "replace"), l.file_size, bytes(l.file_hash),
                bool(l.file_has), bool(l.file_want), l.file_module)

    def pause(self, on):
        self._d.moy_lockstep_pause(self._p, bool(on))

    def poll(self, now):
        return self._d.moy_match_poll(self._p, int(now) & 0xFFFFFFFF)

    def drain(self, now, budget):
        return self._d.moy_match_drain_input(self._p, int(now) & 0xFFFFFFFF, int(budget))

    def end(self, why=0):
        self._d.moy_match_end_why(self._p, int(why))

    def broadcast(self, payload):
        payload = bytes(payload)
        return bool(self._d.moy_match_broadcast(self._p, payload, len(payload)))

    def port_open(self, port, frm):
        return self._d.moy_match_port_open(self._p, _port(port), int(frm))

    def port_close(self, port):
        return self._d.moy_match_port_close(self._p, _port(port))

    def port_send(self, port, body, now):
        body = bytes(body)
        return self._d.moy_match_port_send(self._p, _port(port), body, len(body),
                                           int(now) & 0xFFFFFFFF)

    def port_take(self, port, cap):
        """(sender, bytes) of the oldest record on `port`, None with none
        waiting, or a MOY_MATCH_PORT_* code."""
        mac = ctypes.create_string_buffer(6)
        buf = ctypes.create_string_buffer(_M_MSG)
        n = self._d.moy_match_port_take(self._p, _port(port), mac, buf,
                                        max(0, min(int(cap), _M_MSG)))
        if n == -1:
            return None
        return n if n < 0 else (mac.raw, buf.raw[:n])

    def port_drops(self, port):
        return self._d.moy_match_port_drops(self._p, _port(port))

    def port_sent(self, port):
        return self._d.moy_match_port_sent(self._p, _port(port))

    def port_refused(self, port):
        return self._d.moy_match_port_refused(self._p, _port(port))

    def port_waiting(self, port):
        return self._d.moy_match_port_waiting(self._p, _port(port))

    def ports_open(self):
        return self._d.moy_match_ports_open(self._p)

    def port_gather(self, port, on):
        return self._d.moy_match_port_gather(self._p, _port(port), bool(on))

    def channel_note(self, now):
        name, ch = ctypes.create_string_buffer(24), ctypes.c_int(0)
        kind = self._d.moy_match_channel_note(self._p, int(now) & 0xFFFFFFFF, name, 24,
                                              ctypes.byref(ch))
        return None if kind == 0 else (kind, name.value.decode("utf-8", "replace"), ch.value)

    def action(self):
        buf = ctypes.create_string_buffer(_M_CART)
        why = ctypes.create_string_buffer(48)
        hash = ctypes.create_string_buffer(_START_HASH)
        a = self._d.moy_match_action_file(self._p, buf, _M_CART, why, 48, hash)
        if not a:
            return None
        return (a, buf.value.decode("utf-8", "replace"), why.value.decode("utf-8", "replace"),
                hash.raw)

    def dispatch(self, mac, msg, now, rssi=None):
        msg = bytes(msg)
        self._d.moy_match_dispatch_rssi(
            self._p, bytes(mac)[:6], msg, len(msg), int(now) & 0xFFFFFFFF,
            rssi is not None, 0 if rssi is None else max(-128, min(127, int(rssi))))

    # -- beaming a file (moy_match.h, BEAMING A FILE) --
    def beam_send(self, title, what, size, now, to=None):
        return self._d.moy_match_beam_send_to(self._p, _mac_or_none(to), str(title).encode(),
                                              int(what), int(size), int(now) & 0xFFFFFFFF)

    def beam_room(self):
        return self._d.moy_match_beam_room(self._p)

    def beam_fill(self, buf, n, now):
        """The first `n` bytes of `buf` offered: the count taken."""
        n = max(0, min(int(n), len(buf)))
        return self._d.moy_match_beam_fill(self._p, bytes(buf[:n]), n, int(now) & 0xFFFFFFFF)

    def beam_listen(self, now, frm=None):
        return self._d.moy_match_beam_listen_from(self._p, _mac_or_none(frm),
                                                  int(now) & 0xFFFFFFFF)

    def beam_accept(self, now):
        return self._d.moy_match_beam_accept(self._p, int(now) & 0xFFFFFFFF)

    def beam_refuse(self, why):
        return self._d.moy_match_beam_refuse(self._p, int(why))


    def beam_held(self):
        return self._d.moy_match_beam_held(self._p)

    def beam_take(self, buf, now):
        """The next bytes held, into the writable `buf`: the count."""
        n = len(buf)
        tmp = ctypes.create_string_buffer(n)
        got = self._d.moy_match_beam_take(self._p, tmp, n, int(now) & 0xFFFFFFFF)
        buf[:got] = tmp.raw[:got]
        return got

    def beam_end(self):
        self._d.moy_match_beam_end(self._p)

    def beam_info(self):
        """(role, state, why, title, peer, size, done, what, sent, resent,
        refused, rate, ram), None with no beam."""
        i = _BeamInfo()
        if not self._d.moy_match_beam_info(self._p, ctypes.byref(i)):
            return None
        return (i.role, i.state, i.why, i.title.decode("utf-8", "replace"),
                i.peer.decode("utf-8", "replace"), i.size, i.done, i.what, i.sent,
                i.resent, i.refused, i.rate, i.ram)

    def peers(self):
        """[(mac, name, board, cart, state, seen, cart_id, cart_version,
        lobby_id, cart_size, have, want, proto, rssi, ch)] of every peer row."""
        out = []
        for p in self._m.peers:
            if p.used:
                out.append((bytes(p.mac), p.name.decode("utf-8", "replace"),
                            p.board.decode("utf-8", "replace"),
                            p.cart.decode("utf-8", "replace"), p.state, p.seen,
                            p.cart_id.decode("utf-8", "replace"), p.cart_version,
                            p.lobby_id, p.cart_size, p.have, p.want, p.proto,
                            int(p.rssi) if p.has_rssi else None, p.ch))
        return out

    def begin(self, index, seed, session, cfg):
        return self._d.moy_lockstep_begin(self._p, int(index), int(seed) & 0xFFFFFFFF,
                                          int(session) & 0xFF,
                                          None if cfg is None else cfg.encode()) == 0

    def close(self):
        self._d.moy_lockstep_close(self._p)

    def pending(self, now):
        return bool(self._d.moy_lockstep_pending(self._p, int(now) & 0xFFFFFFFF))

    def due(self, now):
        return bool(self._d.moy_lockstep_due(self._p, int(now) & 0xFFFFFFFF))

    def advance(self, held, now=None):
        got = self._d.moy_lockstep_advance(self._p, int(held) & 0xFFFF,
                                           0 if now is None else int(now) & 0xFFFFFFFF,
                                           now is not None)
        _ADVANCED[0] = self if got == 1 else None
        return got

    def hold(self):
        return self._d.moy_lockstep_hold(self._p)

    def choose(self, index):
        self._d.moy_lockstep_choose(self._p, int(index))

    def resend(self):
        self._d.moy_lockstep_resend(self._p)

    def packet(self, data, now=None):
        data = bytes(data)
        return bool(self._d.moy_lockstep_packet(
            self._p, data, len(data), 0 if now is None else int(now) & 0xFFFFFFFF,
            now is not None))

    def tps(self, now):
        return self._d.moy_lockstep_tps(self._p, int(now) & 0xFFFFFFFF)

    def arm_worlds(self, on):
        self._d.moy_match_world_check(self._p, bool(on))

    def gate(self, now, due):
        return bool(self._d.moy_lockstep_gate(self._p, int(now) & 0xFFFFFFFF, bool(due)))

    def hz_at(self, f):
        return self._d.moy_lockstep_hz_at(self._p, int(f))

    def ms(self, f):
        return self._d.moy_lockstep_ms(self._p, int(f))

    def world_due(self):
        return bool(self._d.moy_lockstep_world_due(self._p))

    def world(self, data):
        data = data.encode() if isinstance(data, str) else bytes(data)
        d = self._d.moy_lockstep_hash(2166136261, data, len(data))
        self._d.moy_lockstep_world(self._p, self._m.s.frame, d or 1)

    def told(self, ticks, digest):
        return bool(self._d.moy_lockstep_told(self._p, int(ticks), int(digest) & 0xFFFFFFFF))

    def tree(self, ticks, digest):
        self._d.moy_lockstep_tree(self._p, int(ticks), int(digest) & 0xFFFFFFFF)

    def expand(self, f16):
        return self._d.moy_lockstep_expand(self._p, int(f16) & 0xFFFF)


# -- the chrome (native/moy_play/moy_chrome.h) -----------------------------------
#
# Each piece is a list of (op, c, scale, x, y, w, h, text) the shell replays
# through its canvas (runtime/shell/chrome_ops.py's `replay`); the kernel rasterises the
# same list for a frame it draws with no VM.

CH_RECT, CH_RECTB, CH_TEXT, CH_GLYPH, CH_ICON = 1, 2, 3, 4, 5
INKS = 21


_CP, _CI, _CS = ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p
_CSIGS = (
    ("moy_chrome_set_inks", [ctypes.POINTER(ctypes.c_int16), _B], None),
    ("moy_chrome_clear", [_CP], None),
    ("moy_chrome_panel", [_CP, _CI, _CI, _B, _CS, _CS], None),
    ("moy_chrome_strip_band", [_CP, _CI, _CI, _B], None),
    ("moy_chrome_strip_cell", [_CP, _CS, _CI, _CI, _CI, _CI, _CI, _CI, _CS, _B], None),
    ("moy_chrome_raster", [_CP, _CP, _CI, _CI, _CP, _CI], None),
    ("moy_chrome_notice", [_CS, _CS, _CS, _U32, ctypes.c_bool], None),
    ("moy_chrome_toast_arm", [_CS, _CS, _CS, _B, _U32], None),
    ("moy_chrome_note", [_CS, _CS, _CS, _U32], None),
    ("moy_chrome_note_pressed", [], ctypes.c_bool),
    ("moy_chrome_ms", [], _U32),
    ("moy_chrome_overlay_draw", [_CP, _CI, _CI, _CP, _U32], _B),
    ("moy_chrome_title", [_CS, ctypes.c_size_t, _CI, _CI], _CI),
    ("moy_chrome_crash_title", [_CS, ctypes.c_size_t, _CS, _CI], _CI),
    ("moy_chrome_fit_text", [_CS, ctypes.c_size_t, _CS, _U32, _U32, _U32, _U32], _CI),
    ("moy_chrome_newer_text", [_CS, ctypes.c_size_t, _CS], _CI),
)
_CREADY = [False]


def _clib():
    d, _ = _play()
    if not _CREADY[0]:
        for name, args, res in _CSIGS:
            f = getattr(d, name)
            f.argtypes = args
            f.restype = res
        _CREADY[0] = True
    return d


def _b(s):
    return (s or "").encode("utf-8", "replace") if not isinstance(s, bytes) else s


def _ops(lst):
    out = []
    raw = lst.text
    for i in range(lst.n):
        o = lst.op[i]
        t = raw[o.s:o.s + o.n].decode("utf-8", "replace") if o.n else ""
        out.append((o.op, o.c, o.scale, o.x, o.y, o.w, o.h, t))
    return out


def _chrome(name, *args, raster=None):
    d = _clib()
    lst = _ChList()
    p = ctypes.cast(ctypes.byref(lst), ctypes.c_void_p)
    getattr(d, name)(p, *args)
    if raster is not None:
        buf, w, h, pal, fs = raster
        pb = (_U16 * 64)(*pal)
        d.moy_chrome_raster(p, ctypes.cast(buf, ctypes.c_void_p), w, h,
                            ctypes.cast(pb, ctypes.c_void_p), fs)
    return _ops(lst)


def chrome_inks(inks, bar_light):
    arr = (ctypes.c_int16 * INKS)(*[(-1 if v is None else int(v)) for v in inks])
    _clib().moy_chrome_set_inks(arr, bool(bar_light))


def chrome_panel(cw, ch, notice, title, text, raster=None):
    return _chrome("moy_chrome_panel", int(cw), int(ch), bool(notice), _b(title),
                   _b(text), raster=raster)


def _say(name, *args):
    buf = ctypes.create_string_buffer(320)
    getattr(_clib(), name)(buf, len(buf), *args)
    return buf.value.decode("utf-8", "replace")


def chrome_say_title(say, line):
    return _say("moy_chrome_title", int(say), int(line or 0))


def chrome_crash_title(text, line):
    return _say("moy_chrome_crash_title", _b(text), int(line or 0))


def chrome_fit_text(title, total, block, free, largest):
    return _say("moy_chrome_fit_text", _b(title), int(total), int(block), int(free),
                int(largest))


def chrome_newer_text(missing):
    return _say("moy_chrome_newer_text", _b(missing))



def chrome_strip_band(cw, bar_h, light):
    return _chrome("moy_chrome_strip_band", int(cw), int(bar_h), bool(light))


def chrome_strip_cell(kind, rect, cs, dy, s, across):
    x, y, w, h = rect
    return _chrome("moy_chrome_strip_cell", _b(kind), int(x), int(y), int(w), int(h),
                   int(cs), int(dy), _b(s), bool(across))


def chrome_notice(title, sub, icon, ms, key=False):
    _clib().moy_chrome_notice(_b(title), _b(sub), _b(icon), max(0, int(ms)), bool(key))


def chrome_toast_arm(head, name, icon, secret, ms):
    _clib().moy_chrome_toast_arm(_b(head), _b(name), _b(icon), bool(secret), max(0, int(ms)))


def chrome_note(head, name, icon, ms):
    _clib().moy_chrome_note(_b(head), _b(name), _b(icon), max(0, int(ms)))


def kernel_ms():
    """The kernel's clock (moy_chrome.h, THE CLOCK): what its frames' `now`
    is, and what the chrome's deadlines are set on."""
    return int(_clib().moy_chrome_ms())


def chrome_note_pressed():
    return bool(_clib().moy_chrome_note_pressed())


def chrome_overlay_draw(buf, w, h, pal, now_ms):
    """What a run the kernel drives shows over its frame at `now_ms`, drawn
    into the RGB565 buffer `buf` (`w` x `h`, its 64-word palette `pal`)."""
    pb = (_U16 * 64)(*pal)
    return bool(_clib().moy_chrome_overlay_draw(ctypes.cast(buf, ctypes.c_void_p), int(w),
                                                int(h), ctypes.cast(pb, ctypes.c_void_p),
                                                int(now_ms) & 0xFFFFFFFF))
