# Map (grep -n a name to jump there):
#   _lua_names     every vendored Lua file the library compiles
#   build          the host's one library, None with no C compiler
#   _img_decode    a paint image decoded by the Python codec for the C side
#   kernel         the audio sessions wired to the audio library
#   HostLuaRun     one Lua run: open, tick, draw, its images and layers
#   play_lib       the Player's library handle
"""The host's Lua run and the kernel's Player, by ctypes.

CPython runs a Lua cart through the C a board runs, not a twin of it: the VM
is native/moycore/moycore_lua.c over moycore_run.c's console -- libmoy's verb
table over the vendored Lua 5.4 with `LUA_32BITS`, the small-object pool, the
layers, paint images and scenes in C -- and its frames are the kernel's Player
(native/moy_play/moy_play.c). `runtime/host/moyhost_lua.c` is the binding's half
(modmoycore.c's, on a board) and says what differs: plain C signatures, the
audio sessions forwarded to runtime/host/audio_binding.py's library (`kernel`
wires them), and a paint image decoded by the Python codec where the C
inflater is not in the build. Everything else -- the loop, the input tables,
the glass, the shell's moy_ui -- is the host's one library
(runtime/host/host_native.py), which this module loads as every binding does.

ONE RUN AT A TIME, as on a board: a new HostLuaRun closes the one before it,
and a closed run answers nothing. `runtime/host/moycore.py` is the module surface the
boards' glue (device/moycore_glue.py) drives, over this.

PIXELS ARE RGB565, as on both boards: the canvas's 64-entry wire table says
what an index looks like (`DeviceCanvas._wire`, byte-swapped on the T-Deck's
panel, rewritten by a cart's SPEC.md 3.1 palette). No compiler means
`available()` is False and there are no Lua carts on the host at all, exactly
as a device build without the native module has none.
"""

import ctypes
import os
import zlib

from . import native_build
from .lua_ext import cfg_blob
from .moyimg import decode_moyimg
from .moycore_face import moycore_svc_chunk_t as SvcChunk, moycore_svc_info_t as SvcInfo
from .moy_play_face import moy_play_info_t as PlayInfo

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = native_build.ROOT
_NATIVE = os.path.join(_ROOT, "native")
_LIBMOY = native_build.LIBMOY                        # the raster + moy.h
_BINDING_DIR = os.path.join(_NATIVE, "moycore", "libmoy")   # libmoy's Lua binding
_MOYCORE = os.path.join(_NATIVE, "moycore")          # the layer glue the boards run
_MOY_GFX = os.path.join(_NATIVE, "moy_gfx")          # the layer restore's kernels
_SPINE = os.path.join(_NATIVE, "moy_spine")          # the JSON scanner, the handle tables
_PLAY = os.path.join(_NATIVE, "moy_play")            # the kernel's Player
_NET = os.path.join(_NATIVE, "moy_net")              # the radio's stream a beam rides
_UI = os.path.join(_NATIVE, "moy_ui")                # moy_chrome's glyph raster
_STORE = os.path.join(_NATIVE, "moy_store")          # the catalogue a launch reads
_KERNEL = os.path.join(_NATIVE, "moy_kernel")        # the loop's upcall classes
_INPUT = os.path.join(_NATIVE, "moy_input")
_AUDIO = os.path.join(_NATIVE, "moy_audio")
_GLASS = os.path.join(_NATIVE, "moy_glass")
_LUA = os.path.join(_NATIVE, "moy_lua", "lua")       # the vendored VM
_LUA_OWN = os.path.join(_NATIVE, "moy_lua")           # its number reader, moy_strtof.c
_SHIM = os.path.join(_HERE, "moyhost_lua.c")
# A deflated chunk's widest window, as a power of two: modmoycore.c's
# MOYCORE_Z_WINDOW, and tools/uitree_lua_freeze.py's WBITS.
Z_WBITS = 12

# The sandbox's source set, matching the boards': the unused stdlibs -- and
# linit.c, whose luaL_openlibs references all of them -- stay out entirely, so
# there is no reachable implementation to be re-exposed by accident. The Lua
# sources carry their own LUA_32BITS in luaconf.h, which is the point of using
# them rather than a system Lua: the host then wraps its integers where the
# boards wrap theirs.
_LUA_SKIP = ("linit.c", "liolib.c", "loslib.c", "loadlib.c", "ldblib.c",
             "lutf8lib.c", "lua.c", "luac.c", "onelua.c")

_RASTER = ("moy.h", "moy_pixel.h", "moy_canvas.c", "moy_sprite.c", "moy_data.c")

_LIB = [None]


def _lua_names():
    """Every vendored Lua file this compiles, sources and headers alike.

    The headers are listed because `native_build` copies what it hashes into
    one self-contained build directory -- and because hashing them is the point:
    the module used to key its cache on the shim, the binding and moy.h, so a
    re-vendored VM (or a changed luaconf.h, which is where LUA_32BITS lives)
    kept serving the .so built from the previous drop.
    """
    return sorted(n for n in os.listdir(_LUA)
                  if (n.endswith(".c") and n not in _LUA_SKIP)
                  or n.endswith(".h"))


# This module's share of the host's one library (runtime/host/host_native.py): the
# Lua run, the kernel's Player, the UI tree engine's Lua face and the run's
# context (native/moycore/moycore_uitree.h, native/moy_ui/moy_ui_run.h).
PART = native_build.Part("lua", list(_RASTER) + [
    "moy_lua.c", "moy_cartpath.h", "moy_p8.c", "moycore_run.h", "moycore_run.c", "moycore_lua.h",
    "moycore_lua.c", "moycore_world.h", "moycore_world.c", "moycore_sandbox.h", "moycore_sandbox.c", "moycore_files.h", "moycore_files.c", "moy_files.h", "moy_files.c",
    "moycore_layers.h", "moycore_superset.h", "moycore_scene.h",
    "moy_gfx_kernels.h", "moy_gfx_kernels.c", "moy_gfx_base.h", "moy_gfx_base.c",
    "moy_text.h", "moy_text.c",
    "moy_shape.h", "moy_shape.c", "moy_path.h", "moy_path.c", "moy_path_faces.h",
    "moy_json.h", "moy_json.c", "moy_htab.h", "moy_htab.c",
    "moy_play.h", "moy_play.c", "moy_play_rule.c", "moy_play_scripts.c", "moy_manifest.h", "moy_rt.h", "moy_rt.c",
    "moy_tick.h", "moy_tick.c", "moy_match.h", "moy_match.c", "moy_match_kernel.c",
    "moy_radio.h", "moy_radio_stream.c", "moy_link.h",
    "moy_crash.h", "moy_chrome.h", "moy_chrome.c",
    "moy_ui.h", "moy_ui_glyph.c", "moy_ui_tables.h", "moy_ui_tables.c",
    "moycore_uitree.h", "moycore_uitree_check.h", "moy_ui.c", "moy_ui_draw.c", "moy_ui_paint.c", "moy_ui_depth.c",
    "moy_ui_parts.c", "moy_ui_interact.c", "moy_ui_api.h", "moy_ui_over_keys.h", "moy_ui_api_int.h", "moy_ui_api.c",
    "moy_ui_api_text.c", "moy_ui_api_kept.c", "moy_ui_api_pan.c", "moy_ui_api_table.c", "moy_ui_api_pop.c",
    "moy_ui_api_host.c",
    "moy_ui_text.h", "moy_ui_icon_paths.h", "moy_ui_inter_faces.h", "moy_ui_text.c",
    "moy_ui_run.h", "moy_ui_run.c",
    "moy_theme.h", "moy_theme.c",
    "moy_canvas.h", "moy_str.h", "moy_str.c", "moy_str_table.h", "moy_str_table.c",
    "moy_cat.h", "moy_cat.c", "moy_load.h", "moy_arena.h", "moy_vol.h", "moy_vol.c",
    "moy_fs.h", "moy_fs.c", "moy_store_host.c", "moy_img.h",
    "moy_loop.h", "moy_idle.h", "moy_perf.h", "moy_input.h", "moy_tpad.h", "moy_aud.h", "moy_buf.h",
    "moy_proc.h", "moy_proc_exit.h", "moy_proc.c", "moy_app_run.h", "moycore_svc.h", "moycore_svc.c", "moy_code_uses.h", "moycore_moybyte.h", "moycore_moybyte.c", "moy_app_lua_rows.h",
] + ["moy_strtof.c"] + _lua_names(), (_LIBMOY, _BINDING_DIR, _LUA, _LUA_OWN, _HERE, _MOYCORE, _MOY_GFX, _SPINE,
                   _PLAY, os.path.join(_PLAY, "libmoy"), _NET, _STORE, _KERNEL, _INPUT, _AUDIO, _GLASS, _UI,
                   os.path.join(_NATIVE, "moy_app")), shim=_SHIM)

# ...and the compiled-cart run's, where WAMR builds for the host
# (runtime/wasm_binding.wamr): runtime/host/moyhost_wasm.c over libmoy's wasm
# binding, the cart's `snd` stream (libmoy's synth at the boards' float) and
# its written files, and a WASI command's table (native/moy_wasm/moy_wasi.c).
WASM_PART = native_build.Part("wasm", (
    "moy_wasm.c", "moy_wasm.h", "moy_cartpath.h", "moy_wasm_footprint.h", "moy_audio.c", "moy_audio.h", "moycore_moybyte.h",
    "moy_files.h", "moy_files.c", "moyhost_wasm.c", "moycore_run.h", "moycore_lua.h", "moy_code_uses.h", "moycore_files.h",
    "moycore_wasm_ext.h", "moycore_wasm_cover.h", "moycore_layers.h", "moycore_world_wasm.h", "moycore_imports.h",
    "moy_ui_run.h", "moy.h", "moy_pixel.h",
    "moy_app_run.h", "moy_proc.h",
    "moy_wasi.c", "moy_wasi.h", "moy_wasi_os_rows.h", "moy_evq.h", "moy_screen_slot.h", "moy_vmq.h", "moy_super.h", "moy_behind.h", "moy_sh.h", "moy_sh_board.h", "moy_sh_prog.h", "moy_log.h", "moy_proc_exit.h"),
    (_LIBMOY, _BINDING_DIR, _HERE, _MOYCORE, _STORE, _UI, _KERNEL,
     os.path.join(_NATIVE, "moy_wasm"), os.path.join(_NATIVE, "moy_sh"), os.path.join(_AUDIO, "libmoy"),
     os.path.join(_NATIVE, "moy_app")))


def build(verbose=False):
    """The host's one library (runtime/host/host_native.py); None with no C
    compiler. It carries the compiled-cart run where WAMR builds."""
    from . import host_native
    return host_native.build(verbose)


_I, _P, _F, _C = ctypes.c_int, ctypes.c_void_p, ctypes.c_float, ctypes.c_char_p
_U32 = ctypes.c_uint32

_SIGS = (
    ("moycore_svc_start", [_U32, _C, ctypes.POINTER(SvcChunk), ctypes.c_size_t, _C,
                           ctypes.c_size_t, _C, _U32, _P, ctypes.POINTER(_U32)], _I),
    ("moycore_svc_stop", [_U32], _I),
    ("moycore_svc_info", [_U32, ctypes.POINTER(SvcInfo)], _I),
    ("moycore_svc_reap", [_U32], _I),
    ("moycore_svc_at", [_U32], _U32),
    ("moycore_svc_tasks", [], ctypes.c_bool),
    ("moycore_svc_step", [], _U32),
    ("moycore_svc_reset", [], None),
    ("moycore_svc_budget", [ctypes.POINTER(_U32)], _U32),
    ("hl_kernel", [_I, _P], None),
    ("hl_page_land", [_P], None),
    ("hl_img_decoder", [_P], None),
    ("hl_new", [_P, _I, _I, _I, _P, _P, _P, _I], _P),
    ("hl_open", [_P, _P, _P, _I], _I),
    ("hl_set_sheet", [_P, _P, _I], None),
    ("hl_set_map", [_P, _P, _I, _I, _I], None),
    ("hl_set_flags", [_P, _P, _I], None),
    ("hl_flag_xor", [_P, _I, _I], None),
    ("hl_set_cfg", [_P, _P, _I], None),
    ("hl_retarget", [_P, _P], None),
    ("hl_set_dispatch", [_P, _P], None),
    ("hl_register", [_P, _C, _I], None),
    ("hl_image_put", [_P, _C, _C, _I], _I),
    ("hl_image_put_at", [_P, _C, _C, ctypes.c_long, ctypes.c_long], _I),
    ("hl_image_held", [_P], ctypes.c_long),
    ("moycore_lua_image_cache", [ctypes.c_size_t], ctypes.c_size_t),
    ("hl_scene_put", [_P, _C, _C, _I], _I),
    ("hl_layer_bind", [_P, _P, _I, _I, _I], _I),
    ("hl_layer_restore", [_P, _P], None),
    ("hl_layer_pixels", [_P, _I, ctypes.POINTER(_P), ctypes.POINTER(_I), ctypes.POINTER(_I)], _I),
    ("hl_exec", [_P, _C, _I, _C, _P, _I], _I),
    ("hl_own", [_P, _U32, _P, _I], _I),
    ("hl_world2d", [_P, ctypes.POINTER(_I), _P, _I], _I),
    ("hl_world2d_digest", [_P], _U32),
    ("hl_call", [_P, _C, _C, _I, _P, _I], _I),
    ("hl_load", [_P, ctypes.POINTER(_C), ctypes.POINTER(_I), ctypes.POINTER(_C),
                 ctypes.POINTER(_C), _I, _C, _P, _P, _I], _I),
    ("hl_layout", [_P, _I, _I, _I, _P, _I], _I),
    ("hl_tick", [_P, _F, _I, _P, _I], _I),
    ("hl_pmem_image", [_P, _P, _I], _I),
    ("hl_pmem_load", [_P, _P, _I], None),
    ("hl_pmem_to", [_P, _C], _I),
    ("hl_pmem_flush", [_P], _I),
    ("hl_world", [_P, _C, _I], _I),
    ("hl_scenes", [_P, _C], _I),
    ("hl_files", [_P, _C, _C, _I], _I),
    ("moycore_files_open", [_C, _C, ctypes.c_size_t], _P),
    ("moycore_files_close", [_P], None),
    ("moycore_files_read", [_P, _C, ctypes.c_size_t, _U32, _P, _U32], ctypes.c_int32),
    ("moycore_files_write", [_P, _C, ctypes.c_size_t, _C, _U32], ctypes.c_int32),
    ("moycore_files_erase", [_P, _C, ctypes.c_size_t], ctypes.c_int32),
    ("moycore_files_list", [_P, _C, ctypes.c_size_t, _U32, _P, _U32], ctypes.c_int32),
    ("moycore_files_sheet", [_C, _P, ctypes.c_size_t], _I),
    ("moycore_files_flags", [_C, _P, ctypes.c_size_t], _I),
    ("hl_menu_label", [_P, _I], _C),
    ("hl_menu", [_P, _I], None),
    ("hl_get_global_num", [_P, _C, ctypes.POINTER(ctypes.c_double)], _I),
    ("hl_get_global_str", [_P, _C, _P, _I], _I),
    ("hl_get_global_len", [_P, _C], _I),
    ("hl_heap_bytes", [_P], _I),
    ("hl_heap_peak_bytes", [_P], _I),
    ("hl_heap_live", [_P], _I),
    ("hl_heap_held", [_P], _I),
    ("hl_handle", [_P], _U32),
    ("hl_runs", [], _I),
    ("hl_get_view", [_P, ctypes.POINTER(_I), ctypes.POINTER(_I)], _I),
    ("hl_split", [ctypes.POINTER(_U32), ctypes.POINTER(_U32)], None),
    ("hl_free", [_P], None),
    ("hl_play_rows", [_I], None),
    ("hl_play_launch", [_C, _C, _I, ctypes.POINTER(_U32)], _I),
    ("hl_play_bind", [_U32, _P, _U32, _P], _I),
    ("hl_play_open", [_U32], _I),
    ("hl_play_frame", [_U32, _I, _F, _I, _I, _I, _I, _I, _I, _I, _I, _I,
                       ctypes.POINTER(_U32)], _I),
    ("hl_play_contacts", [_U32, _P, _I], _I),
    ("hl_play_end", [_U32, _I], _I),
    ("hl_play_info", [_U32, _P], _I),
    ("hl_play_last", [], _U32),
    ("hl_play_info_size", [], ctypes.c_size_t),
)

# hl_kernel's slots: which audio library function each forwarder calls.
(HK_SFX, HK_BEEP, HK_MUSIC, HK_MUSIC_STOP, HK_STOP, HK_LEVEL) = range(6)

# A paint image's decode, by the Python codec (moyhost_lua.c says why).
_IMG_FN = ctypes.CFUNCTYPE(_I, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p,
                           ctypes.c_size_t, ctypes.POINTER(_U32), ctypes.POINTER(_U32))


def _img_decode(text, n, pix, cap, w, h):
    try:
        got = decode_moyimg(ctypes.string_at(text, n).decode("utf-8", "replace"))
    except Exception:  # noqa: BLE001 -- not a picture
        return -1
    if got is None:
        return -1
    iw, ih, idx = got
    w[0], h[0] = iw, ih
    if pix:
        if cap < iw * ih + 1:
            return -2
        ctypes.memmove(pix, bytes(idx), iw * ih)
    return 0


_IMG_CB = _IMG_FN(_img_decode)


def _fn(lib, name):
    return ctypes.cast(getattr(lib, name), _P).value


def kernel(d):
    """Wire the Player's audio forwarders to the host's audio library
    (runtime/host/audio_binding.py, a library of its own: it is compiled
    double-widened for the parity harness). Everything else the Player calls
    -- the loop's upcall counters, the input tables, the glass -- is in this
    same library. No audio library: a session is STALE, which is silence."""
    try:
        from . import audio_binding
        ap = audio_binding.get()._d
        for slot, name in ((HK_SFX, "moy_aud_sfx"), (HK_BEEP, "moy_aud_beep"),
                           (HK_MUSIC, "moy_aud_music"), (HK_MUSIC_STOP, "moy_aud_music_stop"),
                           (HK_STOP, "moy_aud_stop"), (HK_LEVEL, "moy_aud_level")):
            d.hl_kernel(slot, _fn(ap, name))
    except Exception:  # noqa: BLE001 -- no audio library: silence
        pass


def _lib():
    if _LIB[0] is None:
        try:
            path = build()
        except Exception:   # noqa: BLE001
            path = None
        if path is None:
            _LIB[0] = False
        else:
            d = native_build.load_cdll(path, _SIGS)
            if d.hl_play_info_size() != ctypes.sizeof(PlayInfo):
                raise ImportError("moy_play_info_t's layout is not this file's")
            d.hl_img_decoder(ctypes.cast(_IMG_CB, _P))
            d.hl_play_rows(1 if hasattr(d, "hw_runtime") else 0)
            kernel(d)
            import face_ctypes
            face_ctypes.library()       # the kernel's timers on the console's clock
            _LIB[0] = d
    return _LIB[0] or None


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
AQ_MAX = 32
AQ_SFX, AQ_MUSIC, AQ_BEEP, AQ_MUSIC_STOP, AQ_SOUND_STOP, AQ_VOLUME = range(6)


def world_cfg(settings):
    """world2d.settings' tuple as moycore_lua_world2d takes it."""
    actors, events, solid, side, bounds = settings
    return (_I * 9)(actors, events, solid, bool(side), bounds is not None, *(bounds or ()))


class HostLuaRun:
    """A Lua cart run on the host, in the C a board runs (the module's
    docstring), beside the others open. `buf` is the canvas's RGB565 framebuffer, borrowed and never
    copied; `wire` its 64-entry index -> word table (None: libmoy's canonical
    palette). The sheet, map, flags and config are set before the VM opens,
    because the p8 machine seeds from them as it opens."""

    AUDIO_MAX = AQ_MAX
    cart = None         # the cart's folder, whose scripts `load` runs (moycore.run_begin)

    @staticmethod
    def available():
        return _lib() is not None

    def __init__(self, buf, w, h, sheet=None, tilemap=None, wire=None,
                 indexed=None, flags=None, cfg=None, snap=None, aq=None, app=None,
                 folder=None, world=False):
        """`app` is the app's run, moy_app's `run()` bytes, whose role names
        the state opens (native/moy_app/moy_app_lua.h), or None. `folder`,
        the cart's, is where the run reads its pmem and, with `world`, its
        map, tile flags and scenes (native/moycore/moycore_files.h, THE
        RUN'S WORLD), in place of `tilemap` and `flags`."""
        d = _lib()
        if d is None:
            raise RuntimeError("no host lua binding")
        self._d = d
        self.buf = buf
        w, h = int(w), int(h)
        if indexed:
            raise ValueError("host lua: the console is RGB565; an indexed canvas has no run")
        self.indexed = False
        # The snapshot and the audio queue: the caller's int32 arrays (the
        # boards' glue owns them, runtime/host/moycore.py), or the run's own.
        self.snap = (ctypes.c_int32 * SNAP_LEN)() if snap is None else \
            (ctypes.c_int32 * len(snap)).from_buffer(snap)
        self.aq = (ctypes.c_int32 * (1 + AQ_SLOTS * self.AUDIO_MAX))() if aq is None else \
            (ctypes.c_int32 * len(aq)).from_buffer(aq)
        self._cbuf = (ctypes.c_char * len(buf)).from_buffer(buf)
        self._wire = None
        if wire is not None:
            if len(wire) != 64:
                raise ValueError("wire table must have 64 entries")
            self._wire = (ctypes.c_uint16 * 64)(*(int(c) & 0xFFFF for c in wire))
        self._r = d.hl_new(ctypes.cast(self._cbuf, _P), len(buf), w, h,
                           None if self._wire is None else ctypes.cast(self._wire, _P),
                           ctypes.cast(self.snap, _P), ctypes.cast(self.aq, _P),
                           len(self.aq))
        if not self._r:
            # The C checks the buffer against w*h itself: ctypes hands it a bare
            # pointer, so an undersized canvas would be a heap overwrite.
            raise RuntimeError(
                "host lua: could not open a run (canvas %dx%d needs %d bytes, "
                "got %d)" % (w, h, w * h * 2, len(buf)))
        if snap is None:
            self.snap[SNAP_PLAYERS] = 1
        self._sheet_ref = self._map_ref = None
        if sheet is not None:
            pix = sheet.pix if hasattr(sheet, "pix") else sheet
            if not isinstance(pix, bytearray):
                pix = bytearray(pix)
            self._sheet_ref = (ctypes.c_char * len(pix)).from_buffer(pix)
            d.hl_set_sheet(self._r, ctypes.cast(self._sheet_ref, _P), len(pix))
        if tilemap is not None:
            cells = tilemap.cells
            if not isinstance(cells, bytearray):
                cells = bytearray(cells)
            self._map_ref = (ctypes.c_char * len(cells)).from_buffer(cells)
            d.hl_set_map(self._r, ctypes.cast(self._map_ref, _P), len(cells),
                         int(tilemap.w), int(tilemap.h))
        if flags is not None:
            blob = bytes(flags)              # COPIED on the C side
            d.hl_set_flags(self._r, ctypes.c_char_p(blob), len(blob))
        # The config as lua_ext.cfg_blob's pairs: the glue's dict is encoded
        # here (the boards' moycore encodes it in C), a blob taken as it is.
        blob = cfg if isinstance(cfg, (bytes, bytearray)) else cfg_blob(cfg)
        if blob:
            d.hl_set_cfg(self._r, ctypes.c_char_p(blob), len(blob))
        raw = os.fsencode(folder) if folder else None
        if raw is not None and d.hl_world(self._r, raw, int(bool(world))):
            self.close()
            raise MemoryError("host lua: no memory for the map")
        err = ctypes.create_string_buffer(128)
        app = None if app is None else ctypes.c_char_p(bytes(app))
        if d.hl_open(self._r, app, ctypes.cast(err, _P), 128):
            msg = err.value.decode("utf-8", "replace")
            self.close()
            raise RuntimeError("host lua: %s" % (msg or "no VM"))
        if raw is not None and world and d.hl_scenes(self._r, raw):
            self.close()
            raise MemoryError("host lua: no room for the scenes")

    # The dispatch callback's C signature; kept alive on the instance because
    # ctypes collects a CFUNCTYPE object the C side still holds.
    _DISPATCH = ctypes.CFUNCTYPE(_I, _I, _I, ctypes.POINTER(_I),
                                 ctypes.POINTER(_I), ctypes.POINTER(_C),
                                 ctypes.POINTER(_I), ctypes.POINTER(_C))
    KIND_NUM, KIND_STR, KIND_BOOL, KIND_NIL = 0, 1, 2, 3

    def register(self, name, fn):
        """Add a verb libmoy does not bind, counted APP when the cart calls
        it. After __init__, before load()."""
        if not hasattr(self, "_ext"):
            self._ext = []
            self._cb = self._DISPATCH(self._dispatch)
            self._d.hl_set_dispatch(self._r, ctypes.cast(self._cb, _P))
        idx = len(self._ext)
        self._ext.append(fn)
        self._d.hl_register(self._r, name.encode(), idx)

    def image_put(self, name, text):
        """A paint image's .moyimg text for the run's image(name), decoded in
        the run at its first call (moycore_lua.c), or a packed image's
        reference (moy_carts.load), read from the pack at each decode.
        Before load()."""
        if isinstance(text, tuple):
            folder, at, n = text
            if self._d.hl_image_put_at(self._r, str(name).encode(), os.fsencode(folder), at, n) != 0:
                raise MemoryError("image_put: the run holds its images")
            return
        raw = text.encode() if isinstance(text, str) else bytes(text)
        if self._d.hl_image_put(self._r, str(name).encode(), raw, len(raw)) != 0:
            raise MemoryError("image_put: the run holds its images")

    def image_held(self):
        """The bytes the run's decoded images hold (moycore_lua.c's THE
        INDICES ARE A CACHE)."""
        return self._d.hl_image_held(self._r)

    def image_cache(self, nbytes=0):
        """The decoded images' budget, every run's: set to `nbytes` unless
        0, and returned."""
        return self._d.moycore_lua_image_cache(int(nbytes))

    def scene_put(self, name, text):
        """A scene's .moyscene text for the run's scene verbs, which parse
        and draw it in C (native/moycore/moycore_scene.h). Before load(), in
        the cart's scene order."""
        raw = text.encode() if isinstance(text, str) else bytes(text)
        if self._d.hl_scene_put(self._r, str(name).encode(), raw, len(raw)) != 0:
            raise MemoryError("scene_put: the run holds its scenes")

    def layer_bind(self, buf, w, h):
        """Park a layer's RGB565 buffer for the prelude's next make_layer
        canvas (moycore_layers.h). The run keeps it exported until it
        closes."""
        ref = (ctypes.c_char * len(buf)).from_buffer(buf)
        if self._d.hl_layer_bind(self._r, ctypes.cast(ref, _P), len(buf),
                                 int(w), int(h)) != 0:
            raise ValueError("layer_bind: buffer too small")
        if not hasattr(self, "_layer_refs"):
            self._layer_refs = []
        self._layer_refs.append(ref)

    def layer(self, i):
        """Layer `i` as the cart made it: `.w`, `.h` and `._buf`, a live view
        of its RGB565 pixels in the run (a harness's window; None for no such
        layer)."""
        pix, w, h = _P(), _I(0), _I(0)
        if self._d.hl_layer_pixels(self._r, int(i), ctypes.byref(pix),
                                   ctypes.byref(w), ctypes.byref(h)) != 0:
            return None

        class _Layer:
            pass

        lay = _Layer()
        lay.w, lay.h = w.value, h.value
        lay._buf = (ctypes.c_ubyte * (w.value * h.value * 2)).from_address(pix.value)
        return lay

    def layer_restore(self, state):
        """draw_layer through the screen canvas's layer restore state (its
        `_lrs`), or None for libmoy's plain copy. The run keeps it exported
        until it closes or is handed another."""
        ref = None
        if state is not None:
            ref = (ctypes.c_char * len(state)).from_buffer(state)
        self._d.hl_layer_restore(self._r, ctypes.cast(ref, _P) if ref is not None else None)
        self._lrs_ref = ref

    def _dispatch(self, idx, argc, kinds, iargs, sargs, out, sout):
        """C -> Python. 0 nil, 1 the int in out, 2 the string, 3 the boolean,
        5 a tuple of up to eight ints: its length in out[0], then the ints
        (Lua gets them as that many results, as modmoycore.c fans one out)."""
        try:
            fn = self._ext[idx]
            args = []
            for i in range(argc):
                k = kinds[i]
                if k == self.KIND_STR:
                    args.append(sargs[i].decode("utf-8", "replace"))
                elif k == self.KIND_BOOL:
                    args.append(bool(iargs[i]))
                elif k == self.KIND_NIL:
                    args.append(None)
                else:
                    args.append(int(iargs[i]))
            r = fn(*args)
        except Exception:  # noqa: BLE001 -- a raising verb reads as nil, and
            return 0       # the console's own error path reports it
        if r is None:
            return 0
        if r is True or r is False:
            out[0] = 1 if r else 0
            return 3
        if isinstance(r, tuple):
            if len(r) > 8:
                return 0
            try:
                for i, v in enumerate(r):
                    out[1 + i] = int(v)
            except (TypeError, ValueError):
                return 0
            out[0] = len(r)
            return 5
        if isinstance(r, (str, bytes)):
            # PINNED on the instance: sout[0] points into this bytes object
            # until hl_tramp copies it, during this same call.
            self._sret = r.encode("utf-8") if isinstance(r, str) else r
            sout[0] = self._sret
            out[0] = len(self._sret)
            return 2
        try:
            out[0] = int(r)
        except (TypeError, ValueError):
            return 0
        return 1

    @staticmethod
    def _chunk_text(src):
        """A chunk's text as bytes: `src` itself, or, `src` being bytes, that
        text raw-deflated in a window of at most 2**Z_WBITS bytes, inflated
        whole -- a board's moycore inflates it as it parses, through a ring
        of that size (modmoycore.c's run_chunk), and refuses a wider one as
        this does."""
        return src.encode("utf-8") if isinstance(src, str) else zlib.decompress(src, -Z_WBITS)

    def _err(self, rc, err):
        return err.value.decode("utf-8", "replace") if rc else None

    def exec(self, src, name="glue"):
        """Run a chunk that is NOT the cart -- the glue prelude. None, or the
        error text."""
        err = ctypes.create_string_buffer(256)
        b = self._chunk_text(src)
        return self._err(self._d.hl_exec(self._r, b, len(b), name.encode(),
                                         ctypes.cast(err, _P), 256), err)

    def own(self, pid):
        """The run's `moybyte` table, process `pid`'s: None, or the error."""
        err = ctypes.create_string_buffer(256)
        return self._err(self._d.hl_own(self._r, int(pid), ctypes.cast(err, _P), 256), err)

    def world2d(self, settings):
        """The run's 2D event world with world2d.settings': None, or the error."""
        err = ctypes.create_string_buffer(256)
        return self._err(self._d.hl_world2d(self._r, world_cfg(settings), ctypes.cast(err, _P), 256), err)

    def world2d_digest(self):
        return self._d.hl_world2d_digest(self._r)

    def call(self, fn, args):
        """The run's global `fn` with the values of JSON array `args`: None,
        or the error."""
        err = ctypes.create_string_buffer(256)
        b = args.encode("utf-8") if isinstance(args, str) else bytes(args)
        return self._err(self._d.hl_call(self._r, str(fn).encode(), b, len(b),
                                         ctypes.cast(err, _P), 256), err)

    def menu_rows(self):
        """The run's `menuitem` rows, [(index, label)], a label its bytes."""
        rows = [(i, self._d.hl_menu_label(self._r, i)) for i in range(1, 6)]
        return [r for r in rows if r[1] is not None]

    def menu(self, index):
        """Row `index` of the run's own chosen: its next tick's to hear."""
        self._d.hl_menu(self._r, int(index))

    def load(self, chunks, layout=None, cart=None):
        """The chunks given in order, then the cart's own scripts where
        `cart`, its folder, is given (native/moy_play/moy_play.h, THE
        SCRIPTS), then `_layout(*layout)` where `layout` is given and the
        cart defines one, then `_init`: None, or the error. `chunks` is
        [(src, chunkname), ...], a src (folder, file) being a script the C
        reads out of its folder as it parses (modmoycore.c's run_chunk)."""
        chunks = list(chunks or ())
        n = len(chunks)
        bufs = [s[1].encode() if isinstance(s, tuple) else self._chunk_text(s)
                for s, _ in chunks]
        srcs = (_C * n)(*bufs)
        lens = (_I * n)(*[len(b) for b in bufs])
        names = (_C * n)(*[nm.encode() for _, nm in chunks])
        dirs = (_C * n)(*[s[0].encode() if isinstance(s, tuple) else None
                          for s, _ in chunks])
        err = ctypes.create_string_buffer(256)
        lay = (_I * 3)(*layout) if layout is not None else None
        return self._err(self._d.hl_load(self._r, srcs, lens, names, dirs, n,
                                         cart.encode() if cart is not None else None,
                                         ctypes.cast(lay, _P) if lay is not None else None,
                                         ctypes.cast(err, _P), 256), err)

    def layout(self, w, h, fs):
        """The cart's `_layout(w, h, fs)`: True called, False none, or the
        error text (moycore's `layout`)."""
        err = ctypes.create_string_buffer(256)
        rc = self._d.hl_layout(self._r, int(w), int(h), int(fs), ctypes.cast(err, _P), 256)
        return err.value.decode("utf-8", "replace") if rc < 0 else rc > 0

    def tick(self, dt, draw=True):
        """One frame: _update, then _draw unless `draw` is False (a logic-only
        tick, #217). None, or the error text."""
        err = ctypes.create_string_buffer(256)
        return self._err(self._d.hl_tick(self._r, ctypes.c_float(dt), 1 if draw else 0,
                                         ctypes.cast(err, _P), 256), err)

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

    def retarget(self, buf):
        """Point the run at another framebuffer of the same size."""
        self._cbuf = (ctypes.c_char * len(buf)).from_buffer(buf)
        self.buf = buf
        self._d.hl_retarget(self._r, ctypes.cast(self._cbuf, _P))

    def flag_xor(self, n, mask):
        self._d.hl_flag_xor(self._r, int(n), int(mask))

    def pmem_load(self, cells):
        img = (ctypes.c_int32 * 256)(*[int(c) for c in list(cells)[:256]])
        self._d.hl_pmem_load(self._r, ctypes.cast(img, _P), 256)

    def pmem_to(self, path):
        """Whether the run now saves its pmem at `path` while it plays
        (moycore_run_pmem_to)."""
        return bool(self._d.hl_pmem_to(self._r, os.fsencode(path) if path else None))

    def pmem_flush(self):
        """The run's pmem saved now where it moved, and the save waited out
        (moycore_run_pmem_flush): 0, or the save's error."""
        return self._d.hl_pmem_flush(self._r)

    def files(self, path, writable):
        """The cart's files (moy-spec SPEC.md 9.1) bound into the run: its
        folder `path` and its "writable" entries NUL-joined (None for none);
        whether the store opened."""
        joined = writable.encode() if writable else None
        return self._d.hl_files(self._r, path.encode(), joined,
                                len(joined) if joined else 0) == 0

    def pmem(self):
        img = (ctypes.c_int32 * 256)()
        dirty = self._d.hl_pmem_image(self._r, ctypes.cast(img, _P), 256)
        return bool(dirty), list(img)

    def view(self):
        """(w, h) as the cart last declared with view(), or None."""
        w, h = _I(0), _I(0)
        if self._d.hl_get_view(self._r, ctypes.byref(w), ctypes.byref(h)):
            return (w.value, h.value)
        return None

    def get_global(self, name):
        """A cart global as a number or a string, or None."""
        v = ctypes.c_double(0.0)
        if self._d.hl_get_global_num(self._r, name.encode(), ctypes.byref(v)):
            f = v.value
            return int(f) if f == int(f) else f
        n = self._d.hl_get_global_str(self._r, name.encode(), None, 0)
        if n >= 0:
            out = ctypes.create_string_buffer(max(n, 1))
            self._d.hl_get_global_str(self._r, name.encode(), ctypes.cast(out, _P), n)
            return out.raw[:n].decode("utf-8", "replace")
        return None

    def get_global_len(self, name):
        """The length of a table global (Lua's #t), or None."""
        n = self._d.hl_get_global_len(self._r, name.encode())
        return None if n < 0 else n

    def handle(self):
        """The run's handle, a row of the runs open at once
        (native/moycore/moycore_lua.h), or 0 once it has closed."""
        return self._d.hl_handle(self._r) if getattr(self, "_r", None) else 0

    def heap(self):
        """The run's Lua heap in bytes, Lua's own count: exact, no collect."""
        return self._d.hl_heap_live(self._r) if getattr(self, "_r", None) else 0

    def held(self):
        """`heap()` after a full collect: what the run holds on to."""
        return self._d.hl_heap_held(self._r) if getattr(self, "_r", None) else 0

    def close(self):
        if getattr(self, "_r", None):
            self._d.hl_free(self._r)
            self._r = None
        self._layer_refs = []


# -- the kernel's Player (native/moy_play/moy_play.h) ------------------------------

def play_lib():
    """The library the Player is in: the Lua run's, or None."""
    return _lib()
