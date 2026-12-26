"""`device/moycore_glue.py`, EXECUTED (#208's closing residue).

The largest untested SHARED body left in the tree: staged to all three boards
AND the wasm head, and until this file its host coverage was zero -- coverage
reported the module "was never imported". The one lane that ran it,
`tests/test_semantic_traces.py`, drives it inside a desktop MicroPython
subprocess, so it needs `make unix-micropython`, it SKIPS without one, and
nothing it proves is visible to a host coverage sweep. That is the #208 shape:
a body promoted so four consumers can share it, guarded by greps
(`test_board_routing`, `test_moy_button_order`, `test_streaming_sunset`)
that read source text.

Nothing here is transcribed. The real file is loaded and executed against a
fake `moycore` whose CONSTANTS AND VERB NAMES ARE PARSED OUT OF
`native/moycore/modmoycore.c` -- its `moycore_globals_table`, the two
snapshot/audio enums, `AQ_SLOTS`/`AQ_MAX`, and `run_begin`'s arity. So the
double cannot drift from the module it stands in for: a `SNAP_*` slot renamed
in C makes the glue's read raise AttributeError here, and a `run_begin` that
grows an argument fails every construction in this file. That inversion is the
point -- an ABI mismatch between these two bodies is invisible on a host and
presents on glass as a cart that will not start.

NOT reachable from a host, and named rather than faked into looking covered:

* libmoy itself. `tick()` running `_update` and `_draw` in C, the `rnd` seed
  (`RUN.con.rng = mp_hal_ticks_us()` in `run_begin`, the fix for every run of
  every cart drawing the same sequence) and the p8 shim's `__moy_map_masked` /
  `__moy_map_flags` globals all live on the far side of `run_begin`, where a
  fake module is by definition the wrong instrument. `tests/test_moycore_loop.py`
  owns those under the real VM; what is testable here is that the glue calls
  `run_begin` with the shape the C demands, and that is what is pinned.
* the desk's SRAM floor, which the desk's spine sets from board.toml's
  `[lua] desk_floor_kib` (`moycore.set_sram_floor`; docs/chip_divergences_2026-12.md),
  not this file's: a run here only raises it for the radio and puts it back.
* the frame COST the docstrings quote (~1ms of per-frame `_refresh` on the S3).
  Timing is glass work; the structure that bought it -- one `button_masks`
  call instead of sixteen, slot numbers bound once, no per-frame import -- is
  observable here and is what these tests assert.

Mutation-checked per #208: 69 perturbations of the glue and 13 of the shared
`runtime/run/lua_ext.py` beside it (whose handle registry these tests are the only
host execution of), 82 red, no survivors.
"""

import ast
import importlib.util
import os
import re
import sys
import types
from pathlib import Path

import pytest

from tools.wasm_module import format_version
import spec_table

ROOT = Path(__file__).resolve().parent.parent
GLUE_SRC = ROOT / "device" / "moycore_glue.py"
C_SRC = ROOT / "native" / "moycore" / "modmoycore.c"
# The console half's ABI -- the snapshot's slots and the audio queue's ops --
# lives in moycore_run.h, the one copy every tier compiles.
RUN_H = ROOT / "native" / "moycore" / "moycore_run.h"
# The second ABI this file's parser is pointed at: the native draw gates and
# the shape kernel, whose enums device/device_canvas.py mirrors by hand.
GFX_SRC = ROOT / "native" / "moy_gfx" / "modmoy_gfx.c"
GFX_KERNELS = ROOT / "native" / "moy_gfx" / "moy_gfx_kernels.h"
CANVAS_SRC = ROOT / "device" / "device_canvas.py"


# -- the C side, parsed --------------------------------------------------------


def _c_text(path=None):
    src = (path or C_SRC).read_text(encoding="utf-8")
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"//[^\n]*", "", src)


def _c_enum(first, path=None):
    """The enum block that starts with `first`, as {name: value}."""
    text = _c_text(path)
    for block in re.findall(r"enum\s*\{(.*?)\}\s*;", text, flags=re.S):
        if not re.search(r"\b%s\b" % first, block):
            continue
        out, nxt = {}, 0
        for item in block.split(","):
            item = item.strip()
            if not item:
                continue
            if "=" in item:
                name, val = item.split("=", 1)
                m = re.fullmatch(r"\s*(\w+)\s*\+\s*(\d+)\s*", val)
                nxt = out[m.group(1)] + int(m.group(2)) if m else int(val.strip(), 0)
                item = name.strip()
            out[item] = nxt
            nxt += 1
        return out
    raise AssertionError("no enum containing %s in %s" % (first, path or C_SRC))


def _c_define(name, path=None):
    m = re.search(r"^#define\s+%s\s+(\d+)" % name, _c_text(path), flags=re.M)
    assert m, "%s is not #defined in %s" % (name, path or C_SRC)
    return int(m.group(1))


def _c_module_names():
    """Every name `import moycore` exposes, from `moycore_globals_table`."""
    text = _c_text()
    body = text[text.index("moycore_globals_table[]"):]
    body = body[:body.index("};")]
    return {n for n in re.findall(r"MP_ROM_QSTR\(MP_QSTR_(\w+)\)", body)
            if n != "__name__"}


def _c_run_begin_arity():
    m = re.search(r"MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN\(mod_run_begin_obj,"
                  r"\s*(\d+),\s*(\d+),", _c_text())
    assert m, "run_begin's arity is not declared the way this parser reads it"
    assert m.group(1) == m.group(2), "run_begin took optional args"
    return int(m.group(1))


def _c_run_begin_fields():
    """The parameter names from the C's own `run_begin(...)` header comment."""
    src = C_SRC.read_text(encoding="utf-8")
    m = re.search(r"// run_begin\((.*?)\)\s*\n//\s*\n", src, flags=re.S)
    assert m, "run_begin's header comment no longer names its parameters"
    return tuple(p.strip() for p in m.group(1).replace("//", " ").split(","))


C_CONSTS = dict(_c_enum("SNAP_BTN", RUN_H))
C_CONSTS.update(_c_enum("AQ_SFX", RUN_H))
C_CONSTS["AQ_SLOTS"] = _c_define("AQ_SLOTS", RUN_H)
C_CONSTS["AQ_MAX"] = _c_define("AQ_MAX", RUN_H)
C_NAMES = _c_module_names()
RB_ARITY = _c_run_begin_arity()
RB_FIELDS = _c_run_begin_fields()


# -- the doubles ---------------------------------------------------------------


class FakeMoycore(types.ModuleType):
    """`moycore`, with the C's own constant table and nothing invented.

    Only the names `moycore_globals_table` exports are set, so a glue that
    reaches for a slot the module does not have fails here the way it would on
    a board -- which is the drift this double exists to catch.
    """

    def __init__(self):
        super().__init__("moycore")
        for name in C_NAMES:
            if name in C_CONSTS:
                setattr(self, name, C_CONSTS[name])
        self.calls = []
        self.registered = {}
        self.run_begin_args = None
        self.retargets = []
        self.exec_err = None
        self.load_err = None
        self.tick_err = None
        self.register_error = None
        self.view_value = None
        self.split = (1500, 2500)
        self.is_active = True
        self.pmem_image_result = True
        self.pmem_image_fill = None
        self.WORLD_OWN = 1
        self.closes = 0
        self.floor = 24 * 1024            # the T-Deck's, after its boot
        # wasm_open stands in for moycore_wasm_cart over the host's
        # moy_play (the module, main.wasm's head and sha256, the retry's
        # verdict: native/moy_play/moy_play_cart.c) and logs each of the
        # engine's begins as one "wasm_open" call. A retry (native/moy_wasm/
        # README.md, "A cart survives its firmware") is a second begin; set
        # wasm_open_errs to a list to answer each begin in turn instead of
        # the same wasm_open_err always. An answer given as (text, True) is
        # a trap after the module loaded and its _init ran: the session
        # stays open and, as the C does, a further wasm_open before close()
        # raises.
        self.wasm_open_err = None
        self.wasm_open_errs = None
        self.cause = None
        self.layout_ans = True
        self.ran = False
        self.owed_frame = None
        self.owed_lut = None
        self.kept = False
        for verb in ("run_begin", "register", "exec", "load", "layout", "tick",
                     "tick_split", "pmem_image", "pmem_to", "pmem_flush", "retarget", "close",
                     "active", "view", "set_sram_floor", "sram_report", "alloc_stats",
                     "sram_cap_next",
                     "get_global", "wasm_open", "wasm_interp", "take_frames", "frame",
                     "frame_settle", "frame_presented", "frame_kept",
                     "layer_bind", "scene_put", "image_put", "use", "heap"):
            assert verb in C_NAMES, verb
            setattr(self, verb, getattr(self, "_" + verb))

    def _image_put(self, name, text):
        self._log("image_put", name, text)

    def _scene_put(self, name, text):
        self._log("scene_put", name, text)

    def _log(self, verb, *args):
        self.calls.append((verb,) + args)

    def verbs(self):
        return [c[0] for c in self.calls]

    def _run_begin(self, *a):
        if len(a) != RB_ARITY:
            raise TypeError("run_begin: %d args" % RB_ARITY)
        self.run_begin_args = a
        self._log("run_begin")
        return 9                          # the run's row, as the C's handle

    def _use(self, h):
        # Not logged: every call into a run makes its row current first.
        return h == 9

    def _heap(self, h):
        return 4096 if h == 9 else None

    def rb(self, field):
        """One `run_begin` argument, by the C's own parameter name."""
        assert self.run_begin_args is not None, "run_begin never ran"
        return self.run_begin_args[RB_FIELDS.index(field)]

    def _register(self, name, fn):
        if self.register_error is not None and name == self.register_error[0]:
            raise self.register_error[1]
        self.registered[name] = fn
        self._log("register", name)

    def _layer_bind(self, buf, w, h):
        self._log("layer_bind", w, h)

    def _exec(self, src, chunk):
        self._log("exec", src, chunk)
        return self.exec_err

    def _load(self, chunks, layout=None):
        # SPEC.md 4: the WHOLE cart in one call -- a list of (src, chunkname),
        # and an app's (w, h, fs) for its `_layout` before `_init`.
        if layout is None:
            self._log("load", list(chunks))
        else:
            self._log("load", list(chunks), layout)
        return self.load_err

    def _layout(self, w, h, fs):
        self._log("layout", w, h, fs)
        return self.layout_ans

    def _tick(self, dt):
        self._log("tick", dt)
        return self.tick_err

    def _tick_split(self, out=None):
        self._log("tick_split")
        if out is None:
            return self.split
        out[0], out[1] = self.split
        return out

    def _pmem_image(self, arr):
        self._log("pmem_image")
        for i, v in (self.pmem_image_fill or {}).items():
            arr[i] = v
        return self.pmem_image_result

    def _pmem_to(self, path):
        # Not logged: every run names where its pmem goes, right after its begin.
        self.pmem_path = path
        return bool(path)

    def _pmem_flush(self):
        self._log("pmem_flush")
        return 0

    def _retarget(self, buf):
        self.retargets.append(buf)
        self._log("retarget")

    def _close(self):
        self.closes += 1
        self.ran = False
        self._log("close")

    def _active(self):
        return self.is_active

    def _view(self):
        return self.view_value

    def _set_sram_floor(self, kb):
        self._log("set_sram_floor", kb)
        self.floor = kb * 1024

    def _sram_report(self):
        return (self.floor, True, self.floor)

    def _sram_cap_next(self, kb):
        self._log("sram_cap_next", kb)
        return 48 if kb is None else kb

    def _alloc_stats(self):
        return ()

    def _get_global(self, name):
        return None

    def _wasm_open(self, path, main, pages, chip, format, swapped, unsigned_ok=False,
                   writable=None, ring=0, app=None, layout=None, exts=0):
        import moy_play
        if self.ran:
            raise RuntimeError("moycore: wasm_open wants a run begun with vm=False")
        self.cause = None
        found = moy_play.module(path, main, chip, format)
        if found is None:
            return "refused: this cart's %s is not on this console" % (main or "main.wasm")
        module, interp, _size = found
        main = path + "/" + (main or "main.wasm")
        head = moy_play.wasm_head(main)
        self.cause = "missing" if chip is not None and interp else None
        sha = None if interp else moy_play.sha(main)
        rest = (path, swapped, unsigned_ok)
        tail = (writable, ring, app, layout, exts)
        err = self._begin(module, head, pages, sha, *rest, interp, *tail)
        why = moy_play.retry(err) if err and not interp and not self.ran else None
        if why is not None:
            self.cause = why
            err = self._begin(main, head, pages, None, *rest, True, *tail)
        return err

    def _wasm_interp(self):
        return self.cause

    def _begin(self, *a):
        self._log("wasm_open", *a)
        if self.wasm_open_errs is not None:
            err = self.wasm_open_errs.pop(0) if self.wasm_open_errs else None
        else:
            err = self.wasm_open_err
        if isinstance(err, tuple):
            err, self.ran = err
        else:
            self.ran = err is None
        return err

    def _take_frames(self, on, palette=True):
        self._log("take_frames", on, palette)

    def _frame(self, lut_out):
        self._log("frame")
        if self.owed_lut is not None:
            memoryview(lut_out).cast("B")[:] = self.owed_lut
        return self.owed_frame

    def _frame_settle(self):
        self._log("frame_settle")

    def _frame_presented(self, kept=None, off=0):
        self._log("frame_presented", kept, off)

    def _frame_kept(self):
        return self.kept


class Clock:
    """`ticks._since_ms`, injected -- no wall clock anywhere."""

    def __init__(self, ms=0):
        self.ms = ms

    def since_ms(self, start):
        return self.ms - start


class FakeCanvas:
    _bare = False                       # no run's frame open on a panel's own buffers

    def __init__(self, w=320, h=240, wire=None):
        self.w = w
        self.h = h
        self._buf = bytearray(w * h * 2)
        if wire is not None:
            self._wire = wire

    def swap(self):
        """A tier that ping-pongs framebuffers (P4 DPI, T-Deck bounce)."""
        self._buf = bytearray(self.w * self.h * 2)
        return self._buf


class FakeSheet:
    def __init__(self):
        self.pix = bytearray(128 * 128)


class FakeTilemap:
    def __init__(self, w=16, h=16):
        self.w = w
        self.h = h
        self.cells = bytearray(w * h)


class FakeProject:
    def __init__(self, sheet=None, tilemap=None, flags=None):
        self.sheet = sheet
        self.tilemap = tilemap
        self.flags = flags




class FakePlayers:
    def __init__(self, n=1, held=0, pressed=0):
        self.n = n
        self.held = held
        self.pressed = pressed
        self.mask_calls = []

    def count(self):
        return self.n

    def button_masks(self, order, player):
        self.mask_calls.append((order, player))
        return self.held, self.pressed


class FakeInput:
    """The InputState surface `_refresh` reads, with every arm optional.

    Deliberately not a subclass of either real InputState: the fallback lane
    exists precisely because the glue meets input objects it has never heard
    of, and the two real classes are exercised against it below.
    """

    def __init__(self, **kw):
        self.last_key = 0
        self.mask_calls = []
        self._held = set()
        self._pressed = set()
        self.touch = None
        self.touch_error = None
        for k, v in kw.items():
            setattr(self, k, v)

    def button_masks(self, order, player=None, out=None):
        self.mask_calls.append(order)
        h = p = 0
        for i, name in enumerate(order):
            if name in self._held:
                h |= 1 << i
            if name in self._pressed:
                p |= 1 << i
        if out is None:
            return h, p
        out[0], out[1] = h, p
        return out

    def held(self, name):
        return name in self._held

    def steps(self, n):
        return int(bool(self.pressed(n)))

    def pressed(self, name):
        return name in self._pressed

    @property
    def pointer(self):
        """What `widgets.pointer_state` actually reads.

        This fake used to expose a `touch_state()` method, which was the glue's
        old seam -- a method on InputState. There are TWO InputStates (the
        host's and `device/moybyte/input.py`'s) and only one of them ever grew
        it, so the boards got no pointer while every host test passed. The glue
        asks the resolver directly now, so the fake supplies a POINTER.
        """
        if self.touch_error is not None:
            raise self.touch_error
        if self.touch is None:
            return None
        return _FakePointer(*self.touch)


class _FakePointer:
    """x/y/state/ms as `pointer_state` wants to read them off a Pointer."""

    def __init__(self, x, y, state, ms):
        from runtime.moy_input import P_CLICK, P_HELD, P_LIVE

        self.x, self.y, self.ms = x, y, ms
        self._state = state
        self.down = bool(state & P_HELD)
        self.click = bool(state & P_CLICK)
        self._live = bool(state & P_LIVE)

    def live(self):
        return self._live


class MinimalInput:
    """"an input object this file has never heard of" -- the guard's own words.

    No `button_masks`, no `players`, no `touch_state`: every getattr default in
    `_refresh` at once.
    """

    last_key = 0

    def __init__(self, held=(), pressed=()):
        self._held = set(held)
        self._pressed = set(pressed)

    def held(self, name):
        return name in self._held

    def steps(self, n):
        return int(bool(self.pressed(n)))

    def pressed(self, name):
        return name in self._pressed


class FakeFace:
    """The Player's app face: its `ui_room()`, None, a game's whole canvas,
    unless a test sets an app's content_rect; and its `ui_face()`, a game's
    0 unless a test sets one."""

    def __init__(self):
        self.room = None
        self.word = 0

    def ui_room(self):
        return self.room

    def ui_face(self):
        return self.word


class FakePlayer:
    """The Player, as the glue reads it: its app face."""

    def __init__(self):
        self.face = FakeFace()
        self.granted = ()               # its launch check's permissions


class FakeRun:
    """The run the glue plays in (procs.Run's fields it reads). `view` is a
    plain attribute; this counts the writes so `_sync_view`'s
    skip-when-unchanged is observable rather than inferred."""

    def __init__(self, canvas, project=None, start=0):
        self.canvas = canvas
        self.project = project
        self.audio = None
        self.cart_frame = None
        self.view_writes = []
        self.view = None
        self.cart_start_ms = start
        self.player = FakePlayer()

    def __setattr__(self, name, value):
        if name == "view" and "view_writes" in self.__dict__:
            self.view_writes.append(value)
        object.__setattr__(self, name, value)


class FakeWs:
    def __init__(self, canvas=None, inp=None, project=None, start=0):
        self.run = FakeRun(canvas if canvas is not None else FakeCanvas(),
                           project, start)
        self.input = inp if inp is not None else FakeInput()


class NsSession:
    """The run's audio session as the drain sees it: each verb is the
    namespace's recorder of that name, looked up per call so a test can swap
    one."""

    def __init__(self, ns):
        self._ns = ns

    def __getattr__(self, verb):
        return lambda *a: self._ns[verb](*a)


def make_ns(**extra):
    """A cart api namespace shaped like `make_api`'s: the audio closures the
    drain calls, a few libmoy verbs that must NOT be re-registered, and the
    object-valued trio that rides the handle registry."""
    log = []
    ns = {
        "sfx": lambda *a: log.append(("sfx",) + a),
        "music": lambda *a: log.append(("music",) + a),
        "beep": lambda *a: log.append(("beep",) + a),
        "music_stop": lambda *a: log.append(("music_stop",) + a),
        "sound_stop": lambda *a: log.append(("sound_stop",) + a),
        "volume": lambda *a: log.append(("volume",) + a),
        "spr": lambda *a: None,
        "cls": lambda *a: None,
        "rnd": lambda *a: None,
        "scene": lambda *a: log.append(("scene",) + a),
        "text": lambda *a: log.append(("text",) + a),
        "make_layer": lambda w, h: FakeLayer(w, h, log),
        "draw_layer": lambda lay, cx, cy: log.append(("draw_layer", lay, cx, cy)),
        "image": lambda name: ("img", name) if name != "missing" else None,
        "Image": FakeLayer,
        "_moy_cfg": {"speed": 3},
    }
    ns.update(extra)
    ns["_log"] = log
    return ns


class FakeLayerCanvas:
    def __init__(self, w, h):
        self.w = w
        self.h = h
        self._buf = bytearray(w * h * 2)


class FakeLayer:
    """A layer as the glue sees it: the canvas whose pixels it binds, and the
    one Python-side draw a Lua layer still makes (a paint image)."""

    def __init__(self, w, h, log=None):
        self.w = w
        self.h = h
        self._canvas = FakeLayerCanvas(w, h)
        self.log = [] if log is None else log

    def spr(self, *a):
        self.log.append(("layer.spr", self) + a)


LUA_SRC = "function _update() end"


class World:
    """A freshly executed `moycore_glue` over a fresh fake `moycore`.

    Re-loaded per test because `_moycore` and `_since_ms` are MODULE globals
    bound at import: a leaked module would make the second test in a file
    exercise the first one's board.
    """

    NAMES = ("moycore", "runtime.moycore", "ticks", "device_canvas", "moy_wasm")

    def __init__(self, moycore=True, fake_ticks=True,
                 wire_fallback=b"\1" * 128, wasm_chip=None):
        self.saved = {n: sys.modules.get(n, KeyError) for n in self.NAMES}
        try:
            self._load(moycore, fake_ticks, wire_fallback, wasm_chip)
        except BaseException:
            self.close()
            raise

    def _load(self, moycore, fake_ticks, wire_fallback, wasm_chip):
        if wasm_chip is None:
            sys.modules["moy_wasm"] = None     # no engine in this build
        else:
            mw = types.ModuleType("moy_wasm")
            mw.fit = lambda *a: None            # nothing to size
            mw.CHIP = wasm_chip
            mw.FORMAT = format_version()
            sys.modules["moy_wasm"] = mw
        self.clock = Clock()
        self.core = FakeMoycore() if moycore else None
        if moycore:
            sys.modules["moycore"] = self.core
        else:
            sys.modules["moycore"] = None      # PEP 328: raises ImportError
            sys.modules["runtime.moycore"] = None   # ...and the host's binding
        if fake_ticks:                         # the real one, on this clock
            from runtime import ticks
            tk = types.ModuleType("ticks")
            tk.__dict__.update(ticks.__dict__)
            tk._since_ms = self.clock.since_ms
            sys.modules["ticks"] = tk
        if wire_fallback is not None:
            dc = types.ModuleType("device_canvas")
            dc._PAL565_WIRE_BUF = wire_fallback
            dc.PAL565 = (0, 0xF800)
            dc.PAL565_WIRE = (0, 0x00F8)       # a byte-swapped panel
            sys.modules["device_canvas"] = dc
        else:
            sys.modules["device_canvas"] = None
        spec = importlib.util.spec_from_file_location(
            "moycore_glue_under_test", GLUE_SRC)
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)

    def run(self, ws=None, ns=None, src=LUA_SRC):
        self.ws = FakeWs() if ws is None else ws
        self.ns = make_ns() if ns is None else ns
        if self.ws.run.audio is None:
            self.ws.run.audio = NsSession(self.ns)
        return self.mod.MoycoreRun(self.ws, self.ns, src)

    def close(self):
        for name, prev in self.saved.items():
            if prev is KeyError:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = prev


@pytest.fixture
def w():
    world = World()
    try:
        yield world
    finally:
        world.close()


# -- the module is in this build, or it is not ---------------------------------


def test_a_build_without_the_module_yields_no_runtime_rather_than_an_error():
    """`device_boot.runtimes` prints "lua runtime ABSENT" off this None and
    a `"runtime": "lua"` cart opens the Player's runtime-missing panel."""
    world = World(moycore=False)
    try:
        assert world.mod._moycore is None
        assert world.mod.make_moycore_runtime(FakeWs()) is None
    finally:
        world.close()


def test_constructing_a_run_without_the_module_says_so():
    world = World(moycore=False)
    try:
        with pytest.raises(RuntimeError, match="not in this build"):
            world.mod.MoycoreRun(FakeWs(), make_ns(), LUA_SRC)
    finally:
        world.close()


def test_the_factory_binds_the_workstation_and_takes_ns_and_src(w):
    ws = FakeWs()
    factory = w.mod.make_moycore_runtime(ws)
    run = factory(make_ns(), LUA_SRC)
    assert isinstance(run, w.mod.MoycoreRun)
    assert run.ws is ws


# -- run_begin: the ABI the C enforces -----------------------------------------


def test_run_begin_is_called_with_the_arity_the_c_demands(w):
    """`mod_run_begin` raises TypeError on anything but exactly this count, so
    an argument added on one side of the wall is a cart that will not start."""
    w.run()
    assert len(w.core.run_begin_args) == RB_ARITY == len(RB_FIELDS)


def test_the_runs_app_run_reaches_the_open_and_never_the_globals(w):
    """The Player's app run rides the namespace (`_moy_app`, moy_app's
    `run()`) into run_begin, whose Lua state copies it: the run's own grant
    (native/moy_app/moy_app_run.h). It is no verb, so nothing registers it."""
    run = bytes(range(24))
    w.run(ns=make_ns(_moy_app=run))
    assert w.core.rb("app") is run
    assert "_moy_app" not in w.core.registered


def test_a_game_hands_no_app_run(w):
    w.run()
    assert w.core.rb("app") is None


def test_run_begin_receives_the_live_framebuffer_and_its_dimensions(w):
    canvas = FakeCanvas(w=200, h=100)
    w.run(ws=FakeWs(canvas=canvas))
    assert w.core.rb("fb") is canvas._buf
    assert (w.core.rb("w"), w.core.rb("h")) == (200, 100)


def test_the_wire_table_comes_from_this_canvas_not_the_module_constant(w):
    """A cart shipping its own palette (SPEC.md 3.1) leaves the canvas holding
    a PRIVATE table; reading `device_canvas._PAL565_WIRE_BUF` here would draw
    every Lua verb in stock MOY64 while the Python verbs on the same canvas
    honoured the cart's."""
    private = bytearray(b"\2" * 128)
    w.run(ws=FakeWs(canvas=FakeCanvas(wire=private)))
    assert w.core.rb("wire") is private


def test_a_canvas_with_no_wire_table_falls_back_to_the_device_default(w):
    w.run(ws=FakeWs(canvas=FakeCanvas()))
    assert w.core.rb("wire") == b"\1" * 128


def test_no_wire_table_anywhere_passes_none_and_libmoy_uses_the_spec_palette():
    world = World(wire_fallback=None)
    try:
        world.run(ws=FakeWs(canvas=FakeCanvas()))
        assert world.core.rb("wire") is None
    finally:
        world.close()


def test_the_sheet_and_tilemap_cross_as_the_projects_own_buffers(w):
    sheet, tilemap = FakeSheet(), FakeTilemap(w=12, h=9)
    w.run(ws=FakeWs(project=FakeProject(sheet, tilemap)))
    assert w.core.rb("sheet_pix") is sheet.pix
    assert w.core.rb("map_cells") is tilemap.cells
    assert (w.core.rb("map_w"), w.core.rb("map_h")) == (12, 9)


def test_the_cart_tile_flags_cross_to_the_console(w):
    """SPEC.md 3.5's table, the 13th run_begin argument. Unlike the sheet and
    the map this one is COPIED on the C side, so what has to be right here is
    only that the project's 512 bytes are what run_begin is handed -- a glue
    that passed None instead leaves fget reading 0, map(..., layers) drawing
    nothing and the PICO-8 machine mirroring zeros into 0x3000, none of which
    raises anywhere."""
    flags = bytearray(512)
    flags[7] = 0x81
    w.run(ws=FakeWs(project=FakeProject(FakeSheet(), FakeTilemap(), flags)))
    assert w.core.rb("flags") is flags


def test_a_project_with_no_flags_file_passes_none_not_a_stub(w):
    """`None` is the C's signal to zero its own table. A glue that invented an
    empty bytearray here would be indistinguishable today and wrong the moment
    the C learns to tell 'no flags' from 'all zero'."""
    w.run(ws=FakeWs(project=FakeProject(FakeSheet(), FakeTilemap())))
    assert w.core.rb("flags") is None


def test_a_brand_new_project_has_no_sheet_and_no_map_and_says_so(w):
    """`moy_console` holds both by POINTER and libmoy's binding used to
    segfault on `spr(0,0,0)` in an empty cart -- a board reset with no
    message. None here is what makes the C leave `con.sheet`/`con.map` NULL."""
    w.run(ws=FakeWs(project=FakeProject()))
    assert w.core.rb("sheet_pix") is None
    assert w.core.rb("map_cells") is None
    assert (w.core.rb("map_w"), w.core.rb("map_h")) == (0, 0)


def test_a_workstation_with_no_project_at_all_still_starts(w):
    w.run(ws=FakeWs())
    assert w.core.rb("sheet_pix") is None
    assert w.core.rb("map_cells") is None
    assert w.core.rb("flags") is None


def test_the_cart_config_crosses_from_the_namespace(w):
    """As the dict itself, which run_begin encodes into the C table the
    cart's cfg() reads (modmoycore.c's cfg_put): copied in, so nothing of
    the VM's is held by the run, and no table is built on the heap."""
    ns = make_ns()
    w.run(ns=ns)
    assert w.core.rb("cfg") is (ns["_moy_cfg"] or None)


def test_the_snapshot_array_is_sized_from_the_c_layout(w):
    run = w.run()
    assert run.snap.typecode == "i"
    assert len(run.snap) == C_CONSTS["SNAP_LEN"]
    assert run.snap.buffer_info()[1] * run.snap.itemsize >= C_CONSTS["SNAP_LEN"] * 4
    assert w.core.rb("snap") is run.snap


def test_the_audio_queue_mirrors_the_c_cap_rather_than_merely_being_big(w):
    """`AUDIO_MAX` is a copy of the C's `AQ_MAX`; the queue is one header slot
    plus `AQ_SLOTS` int32 per command."""
    run = w.run()
    assert run.AUDIO_MAX == C_CONSTS["AQ_MAX"]
    assert run.aq.typecode == "i"
    assert len(run.aq) == 1 + C_CONSTS["AQ_SLOTS"] * C_CONSTS["AQ_MAX"]
    assert len(run.aq) >= 1 + C_CONSTS["AQ_SLOTS"]     # the C's own floor
    assert w.core.rb("audio_q") is run.aq


def test_the_run_reads_its_pmem_itself_and_saves_it_where_the_console_keeps_it(w):
    """A run in C reads its cells from its folder at its begin and saves them
    itself (native/moycore/moycore_files.h, THE RUN'S WORLD): no cells cross
    from Python, and its save goes to the file the project names."""
    project = FakeProject()
    project.pmem_file = lambda: "/sd/carts/x.moy/pmem.bin"
    w.run(ws=FakeWs(project=project))
    assert w.core.rb("pmem_bytes") is None
    assert w.core.pmem_path == "/sd/carts/x.moy/pmem.bin"


def test_a_run_whose_console_keeps_no_pmem_saves_none(w):
    w.run(ws=FakeWs())
    assert w.core.pmem_path is None


def test_a_run_whose_world_is_its_own_takes_none_from_python(w):
    """`ProjectStore.own_world`: the run reads its map, flags and scenes from
    its folder, and run_begin is handed WORLD_OWN and no flags."""
    project = FakeProject(tilemap=types.SimpleNamespace(cells=bytearray(4), w=2, h=2),
                          flags=bytearray(512))
    project.own_world = lambda: True
    w.run(ws=FakeWs(project=project))
    assert w.core.rb("map_cells") == w.core.WORLD_OWN
    assert w.core.rb("flags") is None


# -- the superset: a DENY list, not an allow list ------------------------------


def test_the_deny_list_is_exactly_what_libmoys_binding_installs():
    """The list the registration loop subtracts is only as good as its
    contents, and every test below derives its namespace FROM it -- so this is
    what stops the whole group agreeing with a wrong list. A verb libmoy gains
    that this set does not learn gets a Python trampoline over its C function,
    silently; a name here that libmoy does NOT install stops moybyte
    registering its own and the cart calls nil."""
    from runtime.lua_ext import LIBMOY_VERBS, NOT_REGISTRABLE

    # make_layer/draw_layer became libmoy core in moy-spec b9dbba1 and moybyte
    # REPLACES them through the prelude -- theirs return nil with no Display
    # seam, ours are object-valued and composite. The one deliberate overlap,
    # which is why they sit in NOT_REGISTRABLE instead.
    overridden = {"make_layer", "draw_layer"}
    assert overridden <= NOT_REGISTRABLE
    installed = spec_table.verbs()
    assert installed - overridden - LIBMOY_VERBS == set(), \
        "libmoy installs verbs LIBMOY_VERBS has not learnt"
    assert LIBMOY_VERBS - installed == set(), \
        "LIBMOY_VERBS names verbs libmoy does not install"


def test_a_moybyte_verb_nobody_remembered_is_registered_anyway(w):
    """The inversion #67 exists for. An allow list silently drops whatever was
    never added to it -- and did. A name neither list mentions must reach the
    cart, because an extra global costs one closure and a missing one is a
    nil-call crash."""
    ns = make_ns(brand_new_verb_2026=lambda: 42)
    w.run(ns=ns)
    assert "brand_new_verb_2026" in w.core.registered
    assert w.core.registered["brand_new_verb_2026"] is ns["brand_new_verb_2026"]
    assert "text" in w.core.registered
    # ...and the placement verbs are not among them: they are the prelude's
    # Lua over the run's C (#214, moycore_scene.h).
    assert "scene" not in w.core.registered
    assert "load_scene" not in w.core.registered


def test_libmoys_own_verbs_are_never_shadowed_by_a_trampoline(w):
    """Registering one would put a Python upcall over the C function, which is
    the opposite of the point of moycore."""
    from runtime.lua_ext import LIBMOY_VERBS

    ns = make_ns(**{v: (lambda *a: None) for v in sorted(LIBMOY_VERBS)})
    w.run(ns=ns)
    assert not (set(w.core.registered) & LIBMOY_VERBS)


def test_the_object_valued_verbs_are_never_registry_entries(w):
    """A trampoline marshals scalars and tuples, so a Layer comes back as
    "unsupported value"; these ride int handles plus the Lua prelude."""
    from runtime.lua_ext import NOT_REGISTRABLE

    w.run()
    assert not (set(w.core.registered) & NOT_REGISTRABLE)


def test_the_native_superset_names_are_never_trampolines(w):
    """col is the run's C (moycore_superset.h): a trampoline registered
    over it would put a crossing back into every frame that calls it, which
    is what the cart path's zero-upcall gate counts."""
    from runtime.lua_ext import NATIVE_NAMES

    w.run()
    assert NATIVE_NAMES >= {"col"}
    assert not (set(w.core.registered) & NATIVE_NAMES)


def test_non_callable_namespace_entries_are_skipped(w):
    ns = make_ns(SOME_CONSTANT=7, some_table={"a": 1})
    w.run(ns=ns)
    assert "SOME_CONSTANT" not in w.core.registered
    assert "some_table" not in w.core.registered
    assert "_moy_cfg" not in w.core.registered


def test_the_deny_lists_are_the_shared_ones_and_not_a_local_copy(w):
    """They lived twice -- here and in `lua_host` -- with 46 names agreeing by
    hand and nothing comparing them."""
    from runtime import lua_ext

    assert w.mod.LIBMOY_VERBS is lua_ext.LIBMOY_VERBS
    assert w.mod.NOT_REGISTRABLE is lua_ext.NOT_REGISTRABLE
    assert w.mod.NO_START is lua_ext.NO_START


# -- the handle route (object-valued verbs) ------------------------------------


def test_the_prelude_runs_before_the_cart_and_after_the_registrations(w):
    """`moycore.register()` between `run_begin` and `load` IS the window a
    cart needs: it captures its globals into locals as it executes."""
    from runtime.lua_ext import prelude_handles

    w.run()
    verbs = [v for v in w.core.verbs() if v != "sram_cap_next"]
    assert verbs[0] == "run_begin"
    assert verbs[-1] == "load"
    assert verbs.count("exec") == len(prelude_handles())
    # EVERY registration, not merely the first: the prelude copies
    # `__layer_new` and its siblings into locals and then nils the
    # globals, so a handle registered after the exec is captured as nil and
    # `make_layer` dies on "attempt to call a nil value".
    last_register = max(i for i, v in enumerate(verbs) if v == "register")
    assert last_register < verbs.index("exec")


def test_the_prelude_is_the_shared_source_and_omits_the_fastmath_half(w):
    """`PRELUDE_FASTMATH` is moy_lua's alone: shadowing libmoy's C `rnd` with
    a Lua one is a pessimisation AND a semantic change -- libmoy's draws from
    the console rng the C seeds, which is the sequence SPEC.md 9 pins."""
    from runtime.lua_ext import prelude_handles, PRELUDE_FASTMATH

    w.run()
    src = "".join(c[1] for c in w.core.calls if c[0] == "exec")
    assert src == "".join(prelude_handles())
    assert PRELUDE_FASTMATH not in src
    assert "function rnd(" not in src


def test_every_handle_the_prelude_consumes_is_registered(w):
    """The two halves are one source (`lua_ext`) precisely because a rename on
    one side is a layer cart dying on "index a nil value".

    The editor family (#112) is the one GATED set: `open_editor` rides the
    `files` permission, so its trampolines exist only for a cart that earned
    it and the prelude guards its whole block on their presence. Asserted in
    both states below rather than exempted, because "registered when granted"
    is the actual invariant and a rename would still break it. The app name
    that reads the Python face's table (`__files_badge`) is gated
    the same way, on the role its permission names, and `__net_send` on
    `multiplayer` (`net` in the namespace)."""
    from runtime.lua_ext import prelude_handles

    w.run()
    # Fields, a metamethod and the prelude's own functions, not handles: a
    # layer's id, canvas and edited mark, an image's id, and the window
    # events' entry, which the console calls (moycore.call). And the layer and scene natives are the RUNTIME's
    # own C (moycore_layers.h, moycore_scene.h), installed by run_begin and
    # hl_new, never registered.
    fields = {"__id", "__img", "__c", "__e", "__index", "__moybyte_event", "__net_msg"}
    natives = {"__layer_canvas", "__layer_verb", "__layer_blit",
               "__layer_new", "__image_handle",
               "__scene_names", "__scene_rows", "__draw_scene", "__backdrop"}
    wanted = set(re.findall(r"__\w+", "".join(prelude_handles()))) - fields - natives
    gated = {n for n in wanted
             if n.startswith("__ed_") or n in ("__files_badge", "__net_send")}
    assert gated, "the editor handles vanished from the prelude"
    # `__moybyte_call` is the run's `moybyte` table's, which its C takes
    # (moycore.own, native/moycore/moycore_moybyte.h), never the prelude's.
    got = {n for n in w.core.registered if n.startswith("__")} - {"__moybyte_call"}
    assert wanted - gated == got, "an UNGATED handle is missing"


def test_the_scene_texts_go_to_the_run_in_order_before_the_prelude(w):
    """The run parses the scenes in C (moycore_scene.h), so the
    texts -- the live Scenes object's, unsaved Editor placement included --
    go over once, in the cart's order (the first is the default active one),
    and the placement verbs are never trampolines."""
    from runtime.widgets import Scenes

    sc = Scenes({"one": "[]", "two": "[{}]"}, ["two", "one"])
    sc.put("one", '[{"tag": "live"}]')
    w.run(ns=make_ns(_moy_scenes=sc))
    puts = [c for c in w.core.calls if c[0] == "scene_put"]
    assert puts == [("scene_put", "two", "[{}]"),
                    ("scene_put", "one", '[{"tag": "live"}]')]
    verbs = w.core.verbs()
    assert verbs.index("scene_put") < verbs.index("exec")
    for name in ("scene", "load_scene"):
        assert name not in w.core.registered, name


def test_the_editor_handles_are_registered_for_a_cart_that_earned_them(w):
    from runtime.lua_ext import prelude_handles

    w.run(ns=make_ns(open_editor=lambda name=None, mode=None: None))
    wanted = set(re.findall(r"__ed_\w+", "".join(prelude_handles())))
    assert wanted <= {n for n in w.core.registered if n.startswith("__")}


def test_the_app_tables_are_registered_for_a_run_holding_their_roles(w):
    """`themes()` and `files.badge` answer from the Python face's tables;
    the role names themselves are the run's C (native/moy_app/moy_app_lua.h)
    and never a trampoline."""
    class Files:
        def badge(self, name):
            return "TXT"

    w.run(ns=make_ns(themes=lambda: ["moy", "contrast"], files=Files(),
                     prefs=object(), set_theme=lambda name: None,
                     open_app=lambda app_id: False))
    reg = w.core.registered
    assert "__files_badge" in reg
    assert not {"themes", "files", "prefs", "set_theme", "open_app"} & set(reg)


def test_the_paint_images_go_to_the_run_before_the_prelude(w):
    """A layer's pixels and a paint image are the run's C (moycore_lua.c):
    the .moyimg texts go over once, and no layer or image handle is a
    trampoline."""
    w.run(ns=make_ns(_moy_images={"bg": "text-of-bg"}))
    assert ("image_put", "bg", "text-of-bg") in w.core.calls
    verbs = w.core.verbs()
    assert verbs.index("image_put") < verbs.index("exec")
    for name in ("__layer_new", "__image_handle"):
        assert name not in w.core.registered, name


# -- a bad verb must not strand the VM -----------------------------------------


def test_a_register_that_raises_closes_the_vm_and_reraises(w):
    w.core.register_error = ("text", ValueError("bad verb"))
    with pytest.raises(ValueError):
        w.run()
    assert w.core.closes == 1
    assert "load" not in w.core.verbs()


def test_a_prelude_that_fails_closes_the_vm_and_names_the_error(w):
    w.core.exec_err = "prelude:3: syntax error"
    with pytest.raises(RuntimeError, match="syntax error"):
        w.run()
    assert w.core.closes == 1
    assert "load" not in w.core.verbs()


def test_a_cart_that_fails_to_load_closes_the_vm_and_names_the_error(w):
    w.core.load_err = "cart:12: unexpected symbol"
    with pytest.raises(RuntimeError, match="cart:12"):
        w.run()
    assert w.core.closes == 1


def test_a_start_that_fails_gives_its_arrays_to_the_next_run(w):
    """The snapshot and audio queue a run takes (`_run_arrays`)
    go back to the spare when its start fails after taking them, as at its
    close, so the launch after a cart that crashed at load makes none."""
    w.core.load_err = "cart:1: unexpected symbol"
    with pytest.raises(RuntimeError):
        w.run()
    spare = list(w.mod._SPARE)
    assert len(spare) == 1
    w.core.load_err = None
    run = w.run()
    assert (run.snap, run.aq) == spare[0] and not w.mod._SPARE
    run.close()
    assert w.mod._SPARE == spare


def test_the_first_spare_arrays_are_made_with_the_runtimes():
    """The pair the first run takes exists before it, made with the
    runtimes at boot: made by the first run, it lasted the boot wherever
    that run had left the gc heap."""
    world = World()
    try:
        world.mod._SPARE.clear()
        world.mod.make_runtimes(FakeWs())
        assert len(world.mod._SPARE) == 1
        spare = world.mod._SPARE[0]
        world.mod.make_runtimes(FakeWs())
        assert world.mod._SPARE == [spare], "one pair, made once"
    finally:
        world.close()
    world = World(moycore=False)
    try:
        world.mod._SPARE.clear()
        world.mod.make_runtimes(FakeWs())
        assert world.mod._SPARE == []
    finally:
        world.close()


def test_a_closed_run_is_no_longer_the_p8_pair_s_holder(w):
    """The reserved PICO-8 pair is lent to a run and the loan ends at its
    close: a holder kept past it held the closed run, its whole object
    graph, until the next p8 run."""
    w.core.p8_memory = lambda mem, rom: None
    w.mod._P8_BUFFERS.extend([bytearray(1), bytearray(1)])
    run = w.run()
    assert w.mod._P8_HOLDER[0] is run
    run.close()
    assert w.mod._P8_HOLDER[0] is None
    again = w.run()
    assert w.mod._P8_HOLDER[0] is again, "the pair is lent again"
    again.close()


class RadioWs(FakeWs):
    """A console whose open cart holds `perms` and whose radio link is up
    or not."""

    def __init__(self, perms=("multiplayer",), link_up=False):
        super().__init__()
        self.perms = perms
        self.link = types.SimpleNamespace(active=link_up)

    def cart_has_perm(self, name):
        return name in self.perms


def lua_run(w, ws):
    w.ws = ws
    w.ns = make_ns()
    ws.run.audio = NsSession(w.ns)
    return w.mod.LuaRuntime(ws)(w.ns, LUA_SRC)


def test_a_multiplayer_cart_runs_with_room_for_the_radio_and_gives_it_back(w):
    """A `net` port opened mid-run starts the radio, whose buffers are
    internal SRAM; on the T-Deck's 24 KB floor the Lua heap had taken them
    and Moy Party Pack's host lobby never heard a Zero (ESP_ERR_NO_MEM)."""
    run = lua_run(w, RadioWs())
    verbs = w.core.verbs()
    assert verbs.index("set_sram_floor") < verbs.index("run_begin")
    assert ("set_sram_floor", w.mod.RADIO_FLOOR_KB) in w.core.calls
    run.close()
    assert w.core.calls[-1] == ("set_sram_floor", 24)
    assert w.core.floor == 24 * 1024


def test_a_run_that_cannot_start_the_radio_keeps_the_boards_floor(w):
    """No "multiplayer", or a radio a match already brought up: no room is
    kept, and the run keeps the SRAM-first speed of the board's floor."""
    for ws in (RadioWs(perms=()), RadioWs(link_up=True)):
        lua_run(w, ws).close()
    assert "set_sram_floor" not in w.core.verbs()


def test_a_run_beside_a_playing_station_keeps_the_radios_room(w):
    """A station's connection and the WiFi driver's buffers take internal
    SRAM through every frame: a run that starts while one plays keeps the
    radio's room whatever its permissions, and gives it back at its end."""
    w.mod._station_plays = lambda: True
    lua_run(w, RadioWs(perms=(), link_up=True)).close()
    assert ("set_sram_floor", w.mod.RADIO_FLOOR_KB) in w.core.calls
    assert w.core.calls[-1] == ("set_sram_floor", 24)


class BleKeyboard:
    settings_capable = True

    def __init__(self, on=True, up=False, paired=(0, b"abcdef"), error=None):
        self.available = up
        self.said = (on, "off", None, paired, error)

    def settings_status(self):
        return self.said


@pytest.fixture
def budget(monkeypatch):
    line = [17 * 1024, None, 38 * 1024, None, 48 * 1024, 1024, 4096, 49 * 1024]
    monkeypatch.setitem(sys.modules, "moy_play",
                        types.SimpleNamespace(sram=lambda: tuple(line), SRAM_BLE=6))
    return line


@pytest.mark.parametrize("where", ("keyboard", "ble_keyboard"))
def test_a_run_leaves_room_for_a_bluetooth_that_is_on_and_not_up(w, budget, where):
    """A paired pad whose start waits, or one refused for memory: the Lua
    heap stays out of its start's room, whatever the cart may do, and beside
    a cart that may start the radio too it leaves both."""
    for kb in (BleKeyboard(), BleKeyboard(paired=None, error="not enough memory")):
        for perms, want in ((), 17 + 49), (("multiplayer",), w.mod.RADIO_FLOOR_KB + 49):
            ws = RadioWs(perms=perms)
            setattr(ws, where, kb)
            lua_run(w, ws).close()
            assert w.core.calls[-1] == ("set_sram_floor", 24)
            assert [c for c in w.core.calls if c[0] == "set_sram_floor"][-2][1] == want


def test_a_bluetooth_off_up_or_with_nothing_paired_takes_no_room(w, budget):
    for kb in (BleKeyboard(on=False), BleKeyboard(up=True), BleKeyboard(paired=None)):
        ws = RadioWs(perms=())
        ws.ble_keyboard = kb
        lua_run(w, ws).close()
    budget[7] = None                            # a P4: its Bluetooth is the C6's
    ws = RadioWs(perms=())
    ws.keyboard = BleKeyboard()
    lua_run(w, ws).close()
    assert "set_sram_floor" not in w.core.verbs()


def test_a_floor_at_or_above_the_radios_is_left_alone(w):
    w.core.floor = w.mod.RADIO_FLOOR_KB * 1024
    lua_run(w, RadioWs()).close()
    assert "set_sram_floor" not in w.core.verbs()


def test_a_run_that_fails_to_start_puts_the_floor_back(w):
    w.core.load_err = "cart:1: unexpected symbol"
    with pytest.raises(RuntimeError):
        lua_run(w, RadioWs())
    assert w.core.calls[-1] == ("set_sram_floor", 24)


def test_only_a_games_vm_takes_internal_sram(w):
    """moycore_lua.c's THE BOUND: a run that is no game's (an app's, a
    wallpaper's) takes its VM from PSRAM; a game's, or a cart that names no
    type, keeps the SRAM-first speed up to the default bound. Asked before
    run_begin, whose row takes it."""
    for kind, want in (("app", 0), ("wallpaper", 0), ("game", None), (None, None)):
        ws = FakeWs(project=types.SimpleNamespace(
            cart={} if kind is None else {"type": kind}))
        w.core.calls.clear()
        lua_run(w, ws).close()
        verbs = w.core.verbs()
        assert verbs.index("sram_cap_next") < verbs.index("run_begin")
        assert ("sram_cap_next", want) in w.core.calls


def test_the_cart_chunk_is_named_for_the_crash_to_code_panel(w):
    """`player_fit._lua_cart_line` parses `cart:12:` out of a runtime error to put
    the caret on the failing line (#24); "@" is Lua's own source-name sigil."""
    w.run()
    load = [c for c in w.core.calls if c[0] == "load"][0]
    assert load[1] == [(LUA_SRC, "@cart")]


def test_what_loads_ahead_of_main_goes_to_load_in_the_same_call(w):
    """`_moy_pre` (the UI tree's layer) and main in ONE load() call, the
    layer first. A cart in a folder hands run_begin its folder instead, and
    load runs its scripts after `_moy_pre` (tests/test_lua_code.py).

    Not exec()s followed by load(): load is where the verb profiler arms and,
    on the host tier, where the PICO-8 machine opens. A shim chunk run outside
    it captures the unwrapped verbs and resolves to the slow Lua fallbacks --
    both silent, and `verbs` is the only meter that sees this tier at all."""
    ns = make_ns()
    ns["_moy_pre"] = [("uitree.lua", "-- layer")]
    w.run(ns=ns)
    load = [c for c in w.core.calls if c[0] == "load"][0]
    assert load[1] == [("-- layer", "@uitree.lua"), (LUA_SRC, "@cart")]
    assert "exec" not in [c[0] for c in w.core.calls
                          if len(c) > 1 and c[1] == "-- layer"]


# -- the shape the Player reads ------------------------------------------------


def test_init_is_none_because_run_begin_already_ran_it(w):
    run = w.run()
    assert run.init is None


def test_draw_is_present_and_empty_rather_than_none(w):
    """A None draw would change the shape every other runtime presents, which
    the Player and its tests both read."""
    run = w.run()
    assert run.draw.__func__ is w.mod.MoycoreRun._draw_noop
    assert run.draw() is None
    assert run.update.__func__ is w.mod.MoycoreRun._update


# -- _refresh ------------------------------------------------------------------


def test_the_buttons_cross_as_one_masks_call_in_the_abi_order(w):
    from runtime.lua_ext import MOY_BUTTONS, NO_START

    inp = FakeInput()
    inp._held = {"up", "a"}
    inp._pressed = {"a"}
    run = w.run(ws=FakeWs(inp=inp))
    run._refresh()
    assert inp.mask_calls == [NO_START]       # a run with no order: start blank
    assert run.snap[C_CONSTS["SNAP_BTN"]] == (1 << MOY_BUTTONS.index("up")
                                              | 1 << MOY_BUTTONS.index("a"))
    assert run.snap[C_CONSTS["SNAP_BTNP"]] == 1 << MOY_BUTTONS.index("a")


def test_an_input_without_button_masks_falls_back_and_agrees_bit_for_bit(w):
    """The guard is BACK because there are TWO InputState classes and the
    boards run the second; removing it dropped a Lua cart into the
    crash-to-code editor with `no attribute button_masks`. The fallback used
    to carry its OWN copy of the order, so the slow path and the fast path
    disagreed about which button the kid pressed."""
    from runtime.lua_ext import MOY_BUTTONS, NO_START

    combos = ({"left"}, {"up", "b"}, {"run"}, set(MOY_BUTTONS), set())
    for held in combos:
        fast = FakeInput()
        fast._held, fast._pressed = set(held), set(held)
        slow = FakeInput()
        slow._held, slow._pressed = set(held), set(held)
        slow.button_masks = None
        a = World()
        b = World()
        try:
            ra = a.run(ws=FakeWs(inp=fast))
            rb = b.run(ws=FakeWs(inp=slow))
            ra._refresh()
            rb._refresh()
            assert list(ra.snap) == list(rb.snap), held
        finally:
            b.close()                    # LIFO: each World restores what the
            a.close()                    # one before it had installed


def test_both_real_input_states_drive_the_snapshot_the_same_way(w):
    """`runtime/shell/input.py` and the boards' table differ in BUTTONS length; the
    snapshot must not."""
    from runtime.input import InputState as HostInput
    from runtime.moy_input import InputTable as BoardInput

    snaps = []
    for cls in (HostInput, BoardInput):
        inp = cls()
        inp.set_button("up", True)
        inp.set_button("b", True)
        inp.begin_frame()
        world = World()
        try:
            run = world.run(ws=FakeWs(inp=inp))
            run._refresh()
            snaps.append(list(run.snap))
        finally:
            world.close()
    assert snaps[0] == snaps[1]


def test_one_player_costs_a_count_and_leaves_the_second_slot_alone(w):
    inp = FakeInput(players=FakePlayers(n=1))
    run = w.run(ws=FakeWs(inp=inp))
    run._refresh()
    assert run.snap[C_CONSTS["SNAP_PLAYERS"]] == 1
    assert inp.players.mask_calls == []
    assert run.snap[C_CONSTS["SNAP_BTN_P1"]] == 0


def test_each_player_fills_its_own_slots_through_the_router(w):
    """Until 2026-08-22 nothing filled them, so libmoy's `players()` answered
    1 forever and the Lua twin of a 2P cart fielded one tank."""
    from runtime.lua_ext import MOY_BUTTONS, NO_START

    inp = FakeInput(players=FakePlayers(n=2, held=0b101, pressed=0b100))
    run = w.run(ws=FakeWs(inp=inp))
    run._refresh()
    assert run.snap[C_CONSTS["SNAP_PLAYERS"]] == 2
    assert inp.players.mask_calls == [(NO_START, 0), (NO_START, 1)]
    for slot in ("SNAP_BTN_P0", "SNAP_BTN_P1"):
        assert run.snap[C_CONSTS[slot]] == 0b101
    for slot in ("SNAP_BTNP_P0", "SNAP_BTNP_P1"):
        assert run.snap[C_CONSTS[slot]] == 0b100
    inp.players.n = 1                       # the second pad gone: it holds nothing
    run._refresh()
    assert run.snap[C_CONSTS["SNAP_BTN_P1"]] == run.snap[C_CONSTS["SNAP_BTNP_P1"]] == 0


def test_an_input_with_no_player_router_reports_one_player(w):
    run = w.run()
    run._refresh()
    assert run.snap[C_CONSTS["SNAP_PLAYERS"]] == 1


def test_the_run_begin_snapshot_declares_one_player_before_any_frame(w):
    """`players()` must never read 0 in `_init`, which runs inside run_begin."""
    run = w.run()
    assert run.snap[C_CONSTS["SNAP_PLAYERS"]] == 1


def test_the_time_slot_is_elapsed_since_the_cart_started(w):
    run = w.run(ws=FakeWs(start=1000))
    w.clock.ms = 1750
    run._refresh()
    assert run.snap[C_CONSTS["SNAP_TIME_MS"]] == 750


def test_a_run_with_no_cart_clock_leaves_the_time_slot_alone(w):
    run = w.run(ws=FakeWs(start=None))
    w.clock.ms = 500
    run._refresh()
    assert run.snap[C_CONSTS["SNAP_TIME_MS"]] == 0


def test_the_host_import_path_reads_the_same_clock():
    """The glue takes `ticks`, which is `runtime.ticks` on the host -- the
    clock the Player stamps with -- and fills the slot: a tier that skipped it
    ran every Lua and compiled cart's time() at 0 plus the tick's own ms."""
    from runtime import ticks
    world = World(fake_ticks=False)
    try:
        assert world.mod._since_ms is ticks._since_ms
        run = world.run(ws=FakeWs(start=ticks._ticks_ms() - 5000))
        run._refresh()
        assert 5000 <= run.snap[C_CONSTS["SNAP_TIME_MS"]] < 6000
    finally:
        world.close()


def test_the_import_of_the_clock_is_hoisted_out_of_the_frame(w):
    """It was an `import` statement executed once per frame."""
    assert w.mod._since_ms == w.clock.since_ms
    sys.modules["ticks"] = None                  # gone mid-run: still fine
    run = w.run(ws=FakeWs(start=0))
    w.clock.ms = 42
    run._refresh()
    assert run.snap[C_CONSTS["SNAP_TIME_MS"]] == 42


def test_the_pointer_crosses_in_the_carts_own_coordinates(w):
    """...FLAGS INTACT, which is the part a boolean fake cannot see.

    The slot carries moy_input.py's P_LIVE/P_HELD/P_CLICK together, because
    h_touch has one slot and touch() has three questions to answer out of it.
    This test used to hand the glue a BOOLEAN and assert the slot was 1 -- true
    of `int(True)` as well, so it went on passing when the contract underneath
    it changed and pinned nothing at all.
    """
    from runtime.moy_input import P_LIVE, P_HELD, P_CLICK

    inp = FakeInput(touch=(11, 22, P_LIVE | P_HELD | P_CLICK, 300))
    run = w.run(ws=FakeWs(inp=inp))
    run._refresh()
    assert run.snap[C_CONSTS["SNAP_TOUCH_X"]] == 11
    assert run.snap[C_CONSTS["SNAP_TOUCH_Y"]] == 22
    assert run.snap[C_CONSTS["SNAP_TOUCH_DOWN"]] == P_LIVE | P_HELD | P_CLICK
    # The MS slot is vestigial: it existed so h_touch could read `held` out of
    # it, and `held` is a flag now. Still in the C ABI, read by nothing.
    assert run.snap[C_CONSTS["SNAP_TOUCH_MS"]] == 0
    # A pointer with nothing held is still a POINTER: the flags have to survive
    # apart, or a hovering mouse reads as no mouse.
    inp.touch = (11, 22, P_LIVE, 0)
    run._refresh()
    assert run.snap[C_CONSTS["SNAP_TOUCH_DOWN"]] == P_LIVE


def test_a_lifted_pointer_reads_down_zero_which_is_touch_returning_nil(w):
    """SPEC.md 7.3: 0 means no pointer at all."""
    inp = FakeInput(touch=(11, 22, 0, 0))
    run = w.run(ws=FakeWs(inp=inp))
    run._refresh()
    assert run.snap[C_CONSTS["SNAP_TOUCH_DOWN"]] == 0


def test_a_pointer_read_that_raises_reports_no_pointer_rather_than_dying(w):
    inp = FakeInput(touch=(5, 6, 3, 9))
    run = w.run(ws=FakeWs(inp=inp))
    run._refresh()
    inp.touch_error = OSError("i2c")
    run._refresh()
    assert run.snap[C_CONSTS["SNAP_TOUCH_DOWN"]] == 0


def test_an_input_with_no_pointer_and_no_masks_and_no_players_still_refreshes(w):
    from runtime.lua_ext import MOY_BUTTONS, NO_START

    run = w.run(ws=FakeWs(inp=MinimalInput(held=("b",), pressed=("b",))))
    run._refresh()
    assert run.snap[C_CONSTS["SNAP_TOUCH_DOWN"]] == 0
    assert run.snap[C_CONSTS["SNAP_PLAYERS"]] == 1
    assert run.snap[C_CONSTS["SNAP_BTN"]] == 1 << MOY_BUTTONS.index("b")


def test_the_last_typed_key_crosses_as_an_int_and_none_reads_zero(w):
    inp = FakeInput(last_key=0x41)
    run = w.run(ws=FakeWs(inp=inp))
    run._refresh()
    assert run.snap[C_CONSTS["SNAP_KEY"]] == 0x41
    assert run.snap[C_CONSTS["SNAP_KEYP"]] == 0, "held, not pressed: the Player's edge is keyp()'s"
    inp.cart_keyp = 0x41
    run._refresh()
    assert run.snap[C_CONSTS["SNAP_KEYP"]] == 0x41
    inp.last_key = None
    run._refresh()
    assert run.snap[C_CONSTS["SNAP_KEY"]] == 0


def test_the_ui_room_crosses_and_a_game_reads_the_whole_canvas(w):
    """The Player's ui_room() is the snapshot's room on a Python-driven tick
    too, the browser's: an app's ui.page lies in its content_rect()."""
    ws = FakeWs(inp=FakeInput())
    run = w.run(ws=ws)
    room = [C_CONSTS["SNAP_ROOM_" + k] for k in "XYWH"]
    ws.run.player.face.room = (0, 18, 320, 222)
    run._refresh()
    assert [run.snap[i] for i in room] == [0, 18, 320, 222]
    ws.run.player.face.room = None
    run._refresh()
    assert [run.snap[i] for i in room] == [0, 0, 0, 0]


def test_the_ui_face_crosses_whole(w):
    """The Player's ui_face() is the snapshot's face word as it is: the RUN
    face reads its bits and its font scale (moy_ui_run.h)."""
    ws = FakeWs(inp=FakeInput())
    run = w.run(ws=ws)
    ws.run.player.face.word = 1 | 2 | 4 | 3 << 8
    run._refresh()
    assert run.snap[C_CONSTS["SNAP_FACE"]] == 1 | 2 | 4 | 3 << 8
    ws.run.player.face.word = 0
    run._refresh()
    assert run.snap[C_CONSTS["SNAP_FACE"]] == 0


def test_an_apps_keys_cross_as_the_event_its_press_and_the_held_modifiers(w):
    """The frame's key event (code | mods << 16), the same again on the tick
    it differs from the one before (its press), and the modifiers held now:
    what a Lua app's ui.key() and ui.mods() read (lua_ext.snap_shared's THE
    KEYS); none in a linked match."""
    ev = 0x106 | 2 << 16                 # Shift+F6
    inp = FakeInput(key_event=ev, mods=2)
    run = w.run(ws=FakeWs(inp=inp))
    s, c = run.snap, C_CONSTS
    run._refresh()
    assert (s[c["SNAP_KEY_EVENT"]], s[c["SNAP_KEY_PRESS"]], s[c["SNAP_MODS"]]) == (ev, ev, 2)
    run._refresh()                       # held: the event stays, its press does not
    assert (s[c["SNAP_KEY_EVENT"]], s[c["SNAP_KEY_PRESS"]]) == (ev, 0)
    inp.key_event, inp.mods = 0, 1
    run._refresh()
    assert (s[c["SNAP_KEY_EVENT"]], s[c["SNAP_KEY_PRESS"]], s[c["SNAP_MODS"]]) == (0, 0, 1)
    inp.key_event, inp.netplay_live = ev, True
    run._refresh()
    assert (s[c["SNAP_KEY_EVENT"]], s[c["SNAP_KEY_PRESS"]], s[c["SNAP_MODS"]]) == (0, 0, 0)


def test_the_slot_numbers_are_bound_once_at_construction(w):
    """They were a module attribute lookup per frame, a dozen times a frame."""
    run = w.run()
    for name in ("SNAP_BTN", "SNAP_BTNP", "SNAP_BTN_P1", "SNAP_BTNP_P1",
                 "SNAP_PLAYERS", "SNAP_TIME_MS", "SNAP_TOUCH_X",
                 "SNAP_TOUCH_Y", "SNAP_TOUCH_DOWN", "SNAP_TOUCH_MS",
                 "SNAP_KEY", "SNAP_FACE", "SNAP_ROOM_X", "SNAP_ROOM_Y",
                 "SNAP_ROOM_W", "SNAP_ROOM_H"):
        delattr(w.core, name)
    run._refresh()                       # reads nothing off the module
    assert run.snap[run._I_KEY] == 0


# -- _update -------------------------------------------------------------------


def test_a_frame_refreshes_then_ticks_then_syncs_the_view_then_drains(w):
    inp = FakeInput(touch=(1, 2, True, 3))
    run = w.run(ws=FakeWs(inp=inp))
    run._update(0.033)                   # settle the framebuffer pointer
    w.core.calls.clear()
    w.ns["_log"].clear()
    inp._held = {"a"}
    w.core.view_value = (128, 120)
    run.aq[0] = 1
    run.aq[1] = C_CONSTS["AQ_MUSIC_STOP"]
    run._update(0.033)
    assert w.core.verbs() == ["tick"]
    assert run.snap[C_CONSTS["SNAP_BTN"]] != 0        # refreshed before tick
    assert run.ws.run.view == (128, 120)
    assert ("music_stop",) in w.ns["_log"]
    assert run.aq[0] == 0


def test_the_dt_reaches_the_c_tick_unchanged(w):
    run = w.run()
    run._update(0.0166)
    assert [c for c in w.core.calls if c[0] == "tick"][-1] == ("tick", 0.0166)


def test_a_tick_error_raises_after_the_frames_view_and_audio_are_handled(w):
    run = w.run()
    w.core.tick_err = "cart:7: attempt to index a nil value"
    run.aq[0] = 1
    run.aq[1] = C_CONSTS["AQ_MUSIC_STOP"]
    with pytest.raises(RuntimeError, match="cart:7"):
        run._update(0.016)
    assert ("music_stop",) in w.ns["_log"]


def test_a_swapped_framebuffer_is_retargeted_and_a_steady_one_is_not(w):
    """A tier that ping-pongs per frame (the P4's DPI pair, the T-Deck's
    bounce) must re-point the canvas exactly as `DeviceCanvas.sync_back` does
    for the Python lanes."""
    canvas = FakeCanvas()
    run = w.run(ws=FakeWs(canvas=canvas))
    run._update(0.016)
    assert w.core.retargets == [canvas._buf]
    run._update(0.016)
    assert len(w.core.retargets) == 1                  # unchanged: no call
    second = canvas.swap()
    run._update(0.016)
    assert w.core.retargets == [w.core.retargets[0], second]
    canvas._buf = w.core.retargets[0]
    run._update(0.016)
    assert len(w.core.retargets) == 3


# -- _sync_view ----------------------------------------------------------------


def test_a_view_declared_in_init_lands_before_the_first_frame(w):
    """`_init` runs inside `run_begin`, so a cart that declares its region
    there must reach `ws.run.view` at construction."""
    w.core.view_value = (128, 120)
    run = w.run()
    assert run.ws.run.view == (128, 120)


def test_an_unchanged_view_costs_one_comparison_and_no_write(w):
    w.core.view_value = (128, 120)
    run = w.run()
    r = run.ws.run
    writes = len(r.view_writes)
    run._sync_view()
    run._sync_view()
    assert len(r.view_writes) == writes


def test_a_cart_that_changes_its_region_at_runtime_is_followed(w):
    run = w.run()
    w.core.view_value = (64, 64)
    run._sync_view()
    assert run.ws.run.view == (64, 64)
    w.core.view_value = None
    run._sync_view()
    assert run.ws.run.view is None


def test_a_console_without_the_field_is_fine(w):
    class NoField:
        def __setattr__(self, name, value):
            raise AttributeError(name)

    ws = FakeWs()
    run = w.run(ws=ws)
    ws.input = NoField()
    w.core.view_value = (10, 10)
    run._sync_view()


# -- _drain_audio --------------------------------------------------------------


def _queue(run, *cmds):
    slots = C_CONSTS["AQ_SLOTS"]
    run.aq[0] = len(cmds)
    for i, cmd in enumerate(cmds):
        p = 1 + i * slots
        for j, v in enumerate(cmd):
            run.aq[p + j] = v


def test_an_empty_queue_costs_one_read(w):
    """Most frames queue nothing, so the early-out is the common path. Proven
    the way the bound slot numbers are: with `AQ_SLOTS` taken off the module,
    anything executing past the guard raises."""
    run = w.run()
    del w.core.AQ_SLOTS
    run._drain_audio()
    assert w.ns["_log"] == []


def test_every_op_is_one_call_on_the_runs_audio_session(w):
    """One kernel call per queued command, on the run's session (ws.run.audio),
    in the queue's order."""
    run = w.run()
    _queue(run,
           (C_CONSTS["AQ_SFX"], 3, 5, 0, 0),
           (C_CONSTS["AQ_SFX"], 4, -1, 0, 0),
           (C_CONSTS["AQ_SFX"], 6, 1, 3, 2),
           (C_CONSTS["AQ_MUSIC"], 2, 1),
           (C_CONSTS["AQ_MUSIC"], 2, 0),
           (C_CONSTS["AQ_BEEP"], 440, 250),
           (C_CONSTS["AQ_MUSIC_STOP"], 0, 0),
           (C_CONSTS["AQ_SOUND_STOP"], 6, 0),
           (C_CONSTS["AQ_SOUND_STOP"], -1, 0),
           (C_CONSTS["AQ_VOLUME"], 7, 0))
    run._drain_audio()
    assert w.ns["_log"] == [
        ("sfx", 3, 5, 0, 0),
        ("sfx", 4, -1, 0, 0),
        ("sfx", 6, 1, 3, 2),
        ("music", 2, True),
        ("music", 2, False),
        ("beep", 440, 0.25),
        ("music_stop",),
        ("sound_stop", 6),
        ("sound_stop", None),
        ("volume", 7),
    ]
    # ...by IDENTITY where the marshalling is the point: `1 == True` in Python,
    # so a tuple compare cannot see `bool(b)` being dropped.
    assert w.ns["_log"][3][2] is True and w.ns["_log"][4][2] is False
    assert isinstance(w.ns["_log"][5][2], float)


def test_order_is_preserved_because_the_queue_is_a_queue(w):
    run = w.run()
    _queue(run, *[(C_CONSTS["AQ_SFX"], i, -1) for i in range(8)])
    run._drain_audio()
    assert [c[1] for c in w.ns["_log"]] == list(range(8))


def test_the_header_is_cleared_before_dispatch_so_a_frame_never_replays(w):
    seen = []
    ns = make_ns()
    ns["sfx"] = lambda *a: seen.append(ns["_run"].aq[0])
    run = w.run(ns=ns)
    ns["_run"] = run
    _queue(run, (C_CONSTS["AQ_SFX"], 1, -1))
    run._drain_audio()
    assert seen == [0]
    run._drain_audio()
    assert len(seen) == 1


def test_one_bad_command_is_not_the_frame(w):
    def boom(*a):
        raise RuntimeError("no audio backend")

    ns = make_ns(sfx=boom)
    run = w.run(ns=ns)
    _queue(run,
           (C_CONSTS["AQ_SFX"], 1, -1),
           (C_CONSTS["AQ_VOLUME"], 4, 0))
    run._drain_audio()
    assert ("volume", 4) in ns["_log"]


def test_an_unknown_op_code_is_ignored(w):
    run = w.run()
    _queue(run, (max(C_CONSTS["AQ_VOLUME"], 0) + 40, 1, 2))
    run._drain_audio()
    assert w.ns["_log"] == []


def test_a_negative_count_is_not_a_drain(w):
    run = w.run()
    run.aq[0] = -1
    run._drain_audio()
    assert w.ns["_log"] == []
    assert run.aq[0] == -1


def test_commands_are_read_at_the_c_stride(w):
    """`AQ_SLOTS` is the op plus three args; reading at any other stride puts
    the next command's fields into this one's."""
    run = w.run()
    _queue(run, (C_CONSTS["AQ_SFX"], 9, 2, 0, 0), (C_CONSTS["AQ_VOLUME"], 5, 0))
    run._drain_audio()
    assert w.ns["_log"] == [("sfx", 9, 2, 0, 0), ("volume", 5)]


# -- frame_split ---------------------------------------------------------------


def test_the_logic_render_split_comes_back_from_the_c_side_in_ms(w):
    """Both halves happen inside our `update()`, so without this the diag
    reads `logic = the whole cart frame, render = 0` -- which compared against
    every per-cart number recorded since #67 reads as a doubling of logic that
    never happened."""
    run = w.run()
    w.core.split = (4200, 8100)
    assert list(run.frame_split()) == [4.2, 8.1]


def test_a_build_whose_module_predates_tick_split_reports_none(w):
    run = w.run()
    del w.core.tick_split
    assert run.frame_split() is None


# -- pmem ----------------------------------------------------------------------


def test_the_runs_pmem_is_saved_by_the_run_at_a_boundary(w):
    run = w.run()
    run.flush_pmem()
    assert w.core.verbs()[-1] == "pmem_flush"


def test_a_closed_vm_is_not_asked_to_save(w):
    run = w.run()
    w.core.is_active = False
    run.flush_pmem()
    assert "pmem_flush" not in w.core.verbs()
    assert run.pmem_cells() is None


def test_a_reader_gets_the_runs_own_cells(w):
    run = w.run()
    w.core.pmem_image_fill = {0: 11, 255: 22}
    cells = run.pmem_cells()
    assert len(cells) == 256 and cells[0] == 11 and cells[255] == 22


# -- close ---------------------------------------------------------------------


def test_closing_saves_the_runs_pmem_and_then_closes_the_vm(w):
    run = w.run()
    w.core.calls.clear()
    run.close()
    assert w.core.verbs() == ["pmem_flush", "close"]


def test_closing_drops_the_registry_that_pins_the_editors(w):
    run = w.run(ns=make_ns(open_editor=lambda name=None, mode=None: object()))
    wakes = len(run._pins)                  # the run's wakes (lua_ext.end_handles)
    w.core.registered["__ed_open"]("notes", "")
    assert len(run._pins) == wakes + 1
    run.close()
    assert run._pins is None


def test_closing_a_run_whose_module_went_away_is_still_a_clean_exit(w):
    """The defensive arms in `flush_pmem` and `close`. Unreachable on a board
    -- `_moycore` is bound at import and a run cannot exist without it -- so
    they are pinned here rather than left as the only untested lines in the
    file."""
    run = w.run()
    w.mod._moycore = None
    assert run.flush_pmem() is None and run.pmem_cells() is None
    run.close()
    assert w.core.closes == 0
    assert run._pins is None


def test_a_failing_pmem_save_still_closes_the_vm(w):
    def exploding():
        raise KeyboardInterrupt

    run = w.run()
    w.core.pmem_flush = exploding
    with pytest.raises(KeyboardInterrupt):
        run.close()
    assert w.core.closes == 1


# -- the two bodies must agree -------------------------------------------------


def _glue_module_reads():
    """Every `_moycore.<name>` the glue touches."""
    src = GLUE_SRC.read_text(encoding="utf-8")
    return set(re.findall(r"_moycore\.(\w+)", src)) | set(
        re.findall(r'getattr\(_moycore, "(\w+)"', src))


def test_every_name_the_glue_reads_is_exported_by_the_c_module():
    """A `SNAP_*` renamed in C is invisible on a host and presents on glass as
    a cart that will not start. The doubles above are built from this same
    table, so this test is what keeps that construction honest."""
    missing = _glue_module_reads() - C_NAMES
    assert not missing, missing


def test_the_executed_body_is_the_file_the_boards_stage():
    """`test_board_routing` keeps the ROUTING greps (a board still calls
    `make_moycore_runtime`); the body assertions are executed above, and both
    are only looking at the same file for as long as this holds."""
    world = World()
    try:
        assert world.mod.__file__ == str(GLUE_SRC)
    finally:
        world.close()
    for board in ("lilygo_t_deck_plus_mainline", "guition_jc3248w535",
                  "esp32_p4_wifi6_touch_lcd_7b", "guition_jc8012p4a1c",
                  "web_runner"):
        toml = (ROOT / "firmware" / board / "board.toml").read_text(
            encoding="utf-8")
        assert "moycore_glue.py" in toml, board


def test_a_dead_pointer_is_dead_even_when_a_game_pointer_still_stands(w):
    """Liveness is the POINTER's, never the game-space mapping of it.

    console.py republishes `input.game_pointer` with a position every frame
    whether or not the pointer is still alive -- it gates only the tap/hold
    flags on it. A resolver that read "there is a game_pointer" as "there is a
    pointer" therefore never expired on a board: found on glass, where a p8
    cart held a cursor over `dungeons & diagrams`' board forever and its d-pad
    was stamped over every frame by the cart's own mouse handler.
    """
    from runtime.moy_input import P_LIVE, P_NONE

    inp = FakeInput(touch=(11, 22, P_LIVE, 0))
    inp.game_pointer = (5, 6, False, False)       # a stale mapping, still there
    run = w.run(ws=FakeWs(inp=inp))
    run._refresh()
    assert run.snap[C_CONSTS["SNAP_TOUCH_X"]] == 5, "the mapping should win the COORDS"
    assert run.snap[C_CONSTS["SNAP_TOUCH_DOWN"]] == P_LIVE

    inp.touch = None                               # ...and now the pointer is gone
    run._refresh()
    assert run.snap[C_CONSTS["SNAP_TOUCH_DOWN"]] == P_NONE, (
        "a game_pointer outlived the pointer it maps")


# -- the OTHER hand-mirrored ABI: moy_gfx's enums in device_canvas -------------
#
# Same failure shape as the moycore constants above, one module over, and
# nothing pinned it: `device/device_canvas.py` restates moy_gfx's state-array
# indices, its gate kinds and mg_shape's `kind` as Python literals, and the two
# sides are ONE BINARY LAYOUT. A slot inserted in the C enum renumbers every
# index after it, the Python keeps writing the old ones, and the gate reads
# camera where it expects clip -- on glass, silently, in the fast lane that
# exists to skip the Python frame. The parser above is already the instrument;
# these tests point it at the second header.


def _py_int_consts(path):
    """Module-level int constants of a Python source, by name. Read as source
    rather than imported: device_canvas pulls in the device tier's flat module
    names, and the layout is literal assignments either way."""
    out = {}
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        tgt, val = node.targets[0], node.value
        pairs = (zip(tgt.elts, val.elts)
                 if isinstance(tgt, ast.Tuple) and isinstance(val, ast.Tuple)
                 else [(tgt, val)])
        for t, v in pairs:
            if (isinstance(t, ast.Name) and isinstance(v, ast.Constant)
                    and isinstance(v.value, int) and not isinstance(v.value, bool)):
                out[t.id] = v.value
    return out


def _mirror(c_enum, c_prefix, py_prefix):
    """{python name: (c name, value)} for the members of one C enum."""
    return {py_prefix + n[len(c_prefix):]: (n, v) for n, v in c_enum.items()}


GFX_MIRRORS = (
    ("ST_CAM_X", GFX_SRC, "ST_", "_ST_"),
    ("GATE_RECT", GFX_SRC, "GATE_", "_GATE_"),
    ("MG_SHAPE_LINE", GFX_KERNELS, "MG_SHAPE_", "_MG_"),
)


@pytest.mark.parametrize("first,src,c_prefix,py_prefix", GFX_MIRRORS)
def test_device_canvas_mirrors_the_moy_gfx_enum_exactly(first, src, c_prefix,
                                                        py_prefix):
    py = _py_int_consts(CANVAS_SRC)
    want = _mirror(_c_enum(first, src), c_prefix, py_prefix)
    for name, (c_name, value) in sorted(want.items()):
        assert name in py, (
            "%s defines %s and device_canvas has no %s" % (src.name, c_name, name))
        assert py[name] == value, (
            "%s = %d in device_canvas, %s = %d in %s"
            % (name, py[name], c_name, value, src.name))


@pytest.mark.parametrize("first,src,c_prefix,py_prefix", GFX_MIRRORS)
def test_device_canvas_mirrors_no_member_the_c_dropped(first, src, c_prefix,
                                                       py_prefix):
    """The other direction: a constant the C no longer has is a Python name
    still being written into the shared array."""
    want = _mirror(_c_enum(first, src), c_prefix, py_prefix)
    stray = {n for n in _py_int_consts(CANVAS_SRC)
             if n.startswith(py_prefix)} - set(want)
    assert not stray, (
        "device_canvas keeps %s, which %s's enum does not define"
        % (sorted(stray), src.name))


# -- the compiled cart (WasmRun) -------------------------------------------------


class _CartProject(FakeProject):
    def __init__(self, cart, **kw):
        super().__init__(**kw)
        self.cart = cart


_MODULE = """
(module
  (import "moy" "cls" (func $cls (param i32)))
  (memory (export "memory") 3 3)
  (func (export "_init"))
  (func (export "_update") (param f32))
  (func (export "_draw") (call $cls (i32.const 1))))
"""


def _compiled(tmp_path, chips=("esp32s3",), memory=3):
    """A compiled cart folder: a module assembled from WAT, and a stand-in
    compiled module per chip (the glue only checks it is there and hands the
    path on -- the engine is what reads it)."""
    from tools import wat
    d = tmp_path / "hello.moy"
    d.mkdir()
    main = d / "main.wasm"
    main.write_bytes(wat.assemble(_MODULE))
    cart = {"path": str(d), "main": "main.wasm", "runtime": "wasm",
            "memory": memory}
    for chip in chips:
        with open(_glue_aot(cart, chip), "wb") as f:
            f.write(b"aot")
    return cart, str(main)


def _glue_aot(cart, chip, format=None):
    """The module file a console of `chip` looks for, by tools/wasm_cart.py's
    name (moy_play.module finds it by the same)."""
    from tools.wasm_cart import aot_name
    return os.path.join(cart["path"], aot_name(cart["main"], chip, format or format_version()))


def _wasm_world(chip="esp32s3"):
    world = World(wasm_chip=chip)
    world.core.WASM = 1
    return world


def test_a_compiled_cart_opens_on_a_console_with_no_vm(tmp_path):
    import hashlib
    cart, main = _compiled(tmp_path)
    world = _wasm_world()
    try:
        ws = FakeWs(project=_CartProject(cart))
        ws.with_sd = lambda fn: fn()
        run = world.mod.WasmRun(ws, make_ns(), None)
        assert world.core.verbs()[:2] == ["run_begin", "wasm_open"]
        assert world.core.rb("vm") is False
        (_v, module, head, pages, sha, cdir, swapped,
         allow_unsigned, interp, writable, ring, app, layout, exts) = world.core.calls[1]
        assert module == cart["path"] + "/main.esp32s3.f%s.aot" % format_version()
        blob = open(main, "rb").read()
        assert blob.startswith(head) and len(head) < len(blob)
        assert pages == 3 and cdir == cart["path"] and swapped is True
        # a cart that does not ask for "full_access" loads signed modules only
        assert allow_unsigned is False
        assert interp is False         # a module by this console's own name -- AOT
        assert exts == 0               # it declares none of Moybyte's extensions
        # the cart declares no writable paths; its files are moycore's C
        assert writable is None
        # nor an audio ring: `snd` keeps moy-spec's queue
        assert ring == 0
        # nor an app run, nor a layout: the namespace hands neither for a game
        assert app is None and layout is None
        assert not run.interp
        assert run.interp_cause is None
        assert sha == hashlib.sha256(blob).hexdigest()
        # the frame is MoycoreRun's: _update ticks, draw is the fused no-op
        assert run.init is None and run.draw() is None
        run.update(1 / 30)
        assert "tick" in world.core.verbs()
    finally:
        world.close()


def test_a_compiled_cart_declaring_scenes_and_images_is_handed_their_texts(tmp_path):
    """Moybyte's extensions a compiled cart declares (lua_ext.WASM_EXTS)
    reach wasm_open as their bits, and the scenes' and paint images' texts
    their imports read go to the run before it (native/moycore/
    moycore_wasm_ext.h); a cart declaring neither is handed none."""
    from runtime.widgets import Scenes
    for i, (exts, want) in enumerate(((["moybyte.scenes", "moybyte.images", "moybyte.prefs"], 7),
                                      (["moybyte.prefs"], 4))):
        (tmp_path / str(i)).mkdir()
        cart, _main = _compiled(tmp_path / str(i))
        cart["extensions"] = exts
        world = _wasm_world()
        try:
            ws = FakeWs(project=_CartProject(cart))
            ns = make_ns(_moy_images={"bg": "text-of-bg"},
                         _moy_scenes=Scenes({"one": "[]"}, ["one"]))
            world.mod.WasmRun(ws, ns, None)
            verbs = world.core.verbs()
            opened = verbs.index("wasm_open")
            call = world.core.calls[opened]
            assert call[13] == want
            puts = [c for c in world.core.calls[:opened] if c[0] in ("image_put", "scene_put")]
            if want & 3:
                assert puts == [("image_put", "bg", "text-of-bg"), ("scene_put", "one", "[]")]
            else:
                assert puts == []
        finally:
            world.close()


def test_the_cart_s_writable_paths_reach_the_binding_joined(tmp_path):
    """The manifest's "writable" entries go to wasm_open as one string, NUL
    between them, which moycore hands libmoy's binding as its list (moy-spec
    SPEC.md 16.12); the store is moycore's C, so nothing of it crosses."""
    cart, _main = _compiled(tmp_path)
    cart["writable"] = ["saves/", "options.cfg"]
    world = _wasm_world()
    try:
        ws = FakeWs(project=_CartProject(cart))
        world.mod.WasmRun(ws, make_ns(), None)
        call = world.core.calls[1]
        assert call[0] == "wasm_open"
        assert len(call) == 14 and call[9] == "saves/\0options.cfg" and call[13] == 0
        assert call[11] is None
    finally:
        world.close()


def test_the_compiled_apps_run_reaches_the_binding(tmp_path):
    """The Player's app run (moy_app's `run()`, on the namespace) goes to
    wasm_open, which the run holds for its imports from the app extension
    and its load's grant check (native/moy_app/moy_app_wasm.h)."""
    cart, _main = _compiled(tmp_path)
    run = bytes(range(24))
    world = _wasm_world()
    try:
        ws = FakeWs(project=_CartProject(cart))
        world.mod.WasmRun(ws, make_ns(_moy_app=run), None)
        call = world.core.calls[1]
        assert call[0] == "wasm_open" and call[11] is run
    finally:
        world.close()


def test_the_cart_s_audio_ring_reaches_the_binding(tmp_path):
    """The manifest's "audio_ring" (docs/os_2026-11/hardware.md section 2) is
    `snd`'s queue depth, which wasm_open hands moycore for the board's ring."""
    cart, _main = _compiled(tmp_path)
    cart["audio_ring"] = 256
    world = _wasm_world()
    try:
        ws = FakeWs(project=_CartProject(cart))
        world.mod.WasmRun(ws, make_ns(), None)
        call = world.core.calls[1]
        assert call[0] == "wasm_open" and call[10] == 256
    finally:
        world.close()


def test_the_load_asks_the_engine_what_the_cart_s_consent_says_now(tmp_path):
    """The cart's consent rides every load as it stands at that load
    (app_perms.admits_unsigned over the Player's launch check): the engine
    lets a module with no signature through only for a cart granted
    "full_access"."""
    cart, _main = _compiled(tmp_path)
    for native in (True, False, True):
        world = _wasm_world()
        try:
            perms = ["full_access"] if native else []
            ws = FakeWs(project=_CartProject(dict(cart, permissions=perms)))
            ws.run.player.granted = tuple(perms)
            world.mod.WasmRun(ws, make_ns(), None)
            assert world.core.calls[1][0] == "wasm_open"
            assert world.core.calls[1][7] is native
        finally:
            world.close()


def test_an_unsigned_refusal_retries_on_the_interpreter(tmp_path):
    """The engine's refusal for a module with no signature (its cart not
    granted "full_access") is not tamper evidence, so WasmRun retries the open on the
    interpreter -- main.wasm itself -- instead of raising
    (native/moy_wasm/README.md, "A cart survives its firmware",
    2026-09-30). The cart plays; run.interp says so, and interp_cause says
    why -- "unsigned", so the Player's notice reads "isn't signed" rather
    than "needs an update"."""
    cart, main = _compiled(tmp_path)
    world = _wasm_world()
    world.core.wasm_open_errs = ["refused: unsigned module", None]
    try:
        ws = FakeWs(project=_CartProject(cart))
        run = world.mod.WasmRun(ws, make_ns(), None)
        assert run.interp
        assert run.interp_cause == "unsigned"
        opens = [c for c in world.core.calls if c[0] == "wasm_open"]
        assert len(opens) == 2
        assert opens[0][1] == cart["path"] + "/main.esp32s3.f%s.aot" % format_version()
        assert opens[0][8] is False            # AOT, tried first
        assert opens[1][1] == main             # the retry is main.wasm itself
        assert opens[1][8] is True              # on the interpreter
        assert world.core.closes == 0
    finally:
        world.close()


def test_a_cart_with_no_module_for_this_chip_runs_on_the_interpreter(tmp_path):
    """A stale or absent module is never opened at all -- it is simply the
    wrong file name -- so the cart goes straight to the interpreter, one
    wasm_open call, no failed attempt logged. interp_cause reads "missing",
    so the Player's notice says the cart needs an update."""
    cart, main = _compiled(tmp_path, chips=("esp32p4",))
    world = _wasm_world("esp32s3")
    try:
        ws = FakeWs(project=_CartProject(cart))
        run = world.mod.WasmRun(ws, make_ns(), None)
        assert run.interp
        assert run.interp_cause == "missing"
        opens = [c for c in world.core.calls if c[0] == "wasm_open"]
        assert len(opens) == 1
        assert opens[0][1] == main
        assert opens[0][8] is True
        assert "run_begin" in world.core.verbs()
    finally:
        world.close()


def test_a_module_of_a_stale_format_runs_on_the_interpreter(tmp_path):
    """A module for this chip under a compiled-code format the engine has
    moved past is named for that format, so this console never finds it:
    the cart plays on the interpreter, interp_cause "missing", and the stale
    file stays in the folder."""
    cart, main = _compiled(tmp_path, chips=())
    stale = _glue_aot(cart, "esp32s3", "0")
    with open(stale, "wb") as f:
        f.write(b"aot")
    world = _wasm_world("esp32s3")
    try:
        ws = FakeWs(project=_CartProject(cart))
        run = world.mod.WasmRun(ws, make_ns(), None)
        assert run.interp and run.interp_cause == "missing"
        opens = [c for c in world.core.calls if c[0] == "wasm_open"]
        assert len(opens) == 1 and opens[0][1] == main and opens[0][8] is True
        assert os.path.isfile(stale)
    finally:
        world.close()


def _browser_world():
    """The browser's engine (native/moy_wasm_web): `moy_wasm` with no
    compiled-module tier, CHIP and FORMAT None."""
    world = _wasm_world()
    world.mod._moy_wasm.CHIP = None
    world.mod._moy_wasm.FORMAT = None
    return world


def test_an_engine_with_no_compiled_tier_runs_main_wasm_at_its_full_speed(tmp_path):
    """The browser runs main.wasm itself on its own engine: no module is
    looked for (the cart's chips' modules are not this console's), none is
    missing, so the run is not `interp` and the Player shows no slow-play
    notice -- and main.wasm needs no hash, key or signature."""
    cart, main = _compiled(tmp_path, chips=("esp32s3", "esp32p4"))
    world = _browser_world()
    try:
        ws = FakeWs(project=_CartProject(cart))
        run = world.mod.WasmRun(ws, make_ns(), None)
        assert not run.interp and run.interp_cause is None
        opens = [c for c in world.core.calls if c[0] == "wasm_open"]
        assert len(opens) == 1
        (_v, module, head, pages, sha, _cdir, _sw, _unknown, interp,
         _writable, _ring, _app, _layout, _exts) = opens[0]
        assert module == main and sha is None and interp is True
        assert open(main, "rb").read().startswith(head) and pages == 3
    finally:
        world.close()


@pytest.mark.parametrize("make", [_wasm_world, _browser_world])
def test_a_cart_without_its_main_wasm_is_refused_by_name(tmp_path, make):
    """main.wasm is the cart. One that has gone between the shelf's scan
    (which lists no cart without its main) and the run is a plain refusal by
    name, before the engine is asked for anything, and the console closes."""
    cart, main = _compiled(tmp_path, chips=())
    os.remove(main)
    world = make()
    try:
        with pytest.raises(RuntimeError) as e:
            world.mod.WasmRun(FakeWs(project=_CartProject(cart)), make_ns(), None)
        assert str(e.value) == "refused: this cart's main.wasm is not on this console"
        assert "wasm_open" not in world.core.verbs() and world.core.closes == 1
    finally:
        world.close()


def test_a_module_this_firmware_cannot_link_reads_as_the_firmware(tmp_path):
    """A load that stops on a helper the module calls and this firmware's
    runtime does not register (#229: `__fixsfdi` on the P4) is retried on
    the interpreter like any non-tamper refusal, but the cause is the
    console's -- "firmware" -- so the Player's notice does not tell the
    player the cart needs an update."""
    cart, main = _compiled(tmp_path)
    world = _wasm_world()
    world.core.wasm_open_errs = [
        "load: AOT module load failed: resolve symbol __fixsfdi failed", None]
    try:
        ws = FakeWs(project=_CartProject(cart))
        run = world.mod.WasmRun(ws, make_ns(), None)
        assert run.interp and run.interp_cause == "firmware"
        opens = [c for c in world.core.calls if c[0] == "wasm_open"]
        assert [o[8] for o in opens] == [False, True]
        assert opens[1][1] == main
    finally:
        world.close()


def test_a_key_mismatch_that_retries_clean_reads_as_missing(tmp_path):
    """A corrupted or mismatched AOT file (rare: the name matched, the
    content did not) is retried on the interpreter same as an absent one,
    and reads the same cause -- "missing", never "unsigned" -- so the
    Player's notice says the cart needs an update, not that it isn't
    signed."""
    cart, main = _compiled(tmp_path)
    world = _wasm_world()
    world.core.wasm_open_errs = ["refused: key mismatch 'opt 2'", None]
    try:
        ws = FakeWs(project=_CartProject(cart))
        run = world.mod.WasmRun(ws, make_ns(), None)
        assert run.interp and run.interp_cause == "missing"
        opens = [c for c in world.core.calls if c[0] == "wasm_open"]
        assert opens[1][1] == main
    finally:
        world.close()


def test_a_key_mismatch_retries_then_a_trap_still_closes_the_console(tmp_path):
    """A corrupted or mismatched AOT file (rare: the name matched, the
    content did not) is retried on the interpreter same as an absent one; if
    THAT also fails, the failure is real and closes the console."""
    cart, _main = _compiled(tmp_path)
    world = _wasm_world()
    world.core.wasm_open_errs = ["refused: key mismatch 'opt 2'", "a trap in _init"]
    try:
        ws = FakeWs(project=_CartProject(cart))
        with pytest.raises(RuntimeError, match="a trap in _init"):
            world.mod.WasmRun(ws, make_ns(), None)
        assert world.core.closes == 1
    finally:
        world.close()


def test_an_import_at_another_type_is_never_retried_on_the_interpreter(tmp_path):
    """A module refused for an import its table holds at another type (Doom's
    level-1 `touch(out)` on a level-2 console) is main.wasm's import too, so
    the interpreter cannot link it either: WasmRun raises the refusal after
    ONE open, never a second (on a T-Deck that retry ran out of memory with
    the VM down), and closes the console once."""
    cart, _main = _compiled(tmp_path)
    world = _wasm_world()
    err = "imports moy.touch, which is not in the import table at that type"
    world.core.wasm_open_errs = [err, None]
    try:
        ws = FakeWs(project=_CartProject(cart))
        with pytest.raises(RuntimeError, match="at that type"):
            world.mod.WasmRun(ws, make_ns(), None)
        assert [c[8] for c in world.core.calls if c[0] == "wasm_open"] == [False]
        assert world.core.closes == 1
    finally:
        world.close()


def test_a_trap_in_init_is_the_carts_own_error_and_never_retries(tmp_path):
    """A module that loaded and ran its _init is past every reason to retry
    on the interpreter: a trap there is the cart's own error (here the
    native stack check's, with its note), so WasmRun raises it, closes the
    session once, and never opens the cart a second time -- which would run
    _init twice, or be refused by the session still open."""
    cart, _main = _compiled(tmp_path)
    world = _wasm_world()
    trap = ("Exception: native stack overflow [stack 0x4ff00000+0 bound +2048 "
            "set +2048 free 13000 frame 96 here]")
    world.core.wasm_open_errs = [(trap, True)]
    try:
        ws = FakeWs(project=_CartProject(cart))
        with pytest.raises(RuntimeError) as exc:
            world.mod.WasmRun(ws, make_ns(), None)
        assert str(exc.value) == trap
        assert [c[0] for c in world.core.calls].count("wasm_open") == 1
        assert world.core.closes == 1
    finally:
        world.close()


def test_a_bad_signature_never_retries(tmp_path):
    """Tamper evidence -- a signature present but wrong -- is the one AOT
    refusal that stays a hard refusal: no interpreter retry, straight to the
    ordinary error panel."""
    cart, _main = _compiled(tmp_path)
    world = _wasm_world()
    world.core.wasm_open_err = "refused: bad signature"
    try:
        ws = FakeWs(project=_CartProject(cart))
        with pytest.raises(RuntimeError, match="bad signature"):
            world.mod.WasmRun(ws, make_ns(), None)
        opens = [c for c in world.core.calls if c[0] == "wasm_open"]
        assert len(opens) == 1
        assert world.core.closes == 1
    finally:
        world.close()


def test_a_manifest_without_memory_is_refused_before_anything_loads(tmp_path):
    cart, _main = _compiled(tmp_path, memory=None)
    world = _wasm_world()
    try:
        ws = FakeWs(project=_CartProject(cart))
        with pytest.raises(RuntimeError, match="memory"):
            world.mod.WasmRun(ws, make_ns(), None)
        assert world.core.verbs() == []
    finally:
        world.close()


def test_the_runtimes_map_names_what_the_build_carries():
    world = _wasm_world()
    try:
        assert sorted(world.mod.make_runtimes(FakeWs())) == ["lua", "wasm"]
    finally:
        world.close()
    world = World()                    # moycore, no engine
    try:
        assert sorted(world.mod.make_runtimes(FakeWs())) == ["lua"]
    finally:
        world.close()
    world = World(moycore=False)
    try:
        assert world.mod.make_runtimes(FakeWs()) == {}
    finally:
        world.close()


# -- the fit check's report (Player: a cart too big for the board) ---------------


def test_the_runtime_asks_its_engine_to_fit_the_cart_in_c(tmp_path):
    """The Player's fit check is the engine's, read whole in C (moy_wasm.fit:
    the module this console loads, its shape, the engine's sizing and what
    the board can give it): the runtime hands over the cart's folder, main
    and declared pages, and answers what the engine says."""
    cart, _main = _compiled(tmp_path, chips=("esp32s3", "esp32p4"))
    world = _wasm_world("esp32s3")
    try:
        asked = []
        world.mod._moy_wasm.fit = lambda *a: asked.append(a) or (1, 2, 3, 4)
        world.mod._moy_wasm.mem = lambda: (90_000, 50_000, 40_000, 2_900_000, 1_900_000)
        rt = world.mod.make_wasm_runtime(FakeWs(project=_CartProject(cart)))
        assert rt.fit(cart) == (1, 2, 3, 4)
        assert rt.fit(dict(cart, main="game.wasm")) == (1, 2, 3, 4)
        assert asked == [(cart["path"], "main.wasm", 3), (cart["path"], "game.wasm", 3)]
        # the refit after the reservation asks the engine to make the room
        # it reads: the caches dropped first (#389)
        assert rt.fit_room(cart) == (1, 2, 3, 4)
        assert asked[-1] == (cart["path"], "main.wasm", 3, True)
        assert rt.memory() == (2_900_000, 1_900_000)
        # and it is still the factory the Player calls to start the run
        assert isinstance(rt(make_ns(), None), world.mod.WasmRun)
    finally:
        world.close()


def test_nothing_to_measure_leaves_the_refusal_to_the_load(tmp_path):
    """No "memory" declared, or no cart path at all: genuinely nothing to
    size, so the load's own refusal is what the kid sees, by name."""
    cart, _main = _compiled(tmp_path, chips=("esp32p4",))
    world = _wasm_world("esp32s3")
    try:
        asked = []
        world.mod._moy_wasm.fit = lambda *a: asked.append(a)
        rt = world.mod.make_wasm_runtime(FakeWs())
        assert rt.fit(dict(cart, memory=None)) is None
        assert rt.fit({"memory": 3}) is None       # no "path"
        assert asked == []
    finally:
        world.close()


def test_an_open_that_raises_closes_the_console(tmp_path):
    """The engine raises MemoryError when it cannot hold the module file. A
    run left open would refuse every later cart's run_begin ("a run is
    already open"), Lua carts included."""
    cart, _main = _compiled(tmp_path)
    world = _wasm_world()

    def _no_psram(*a):
        world.core._log("wasm_open", *a)
        raise MemoryError("no PSRAM for the module file")
    world.core.wasm_open = _no_psram
    try:
        ws = FakeWs(project=_CartProject(cart))
        with pytest.raises(MemoryError):
            world.mod.WasmRun(ws, make_ns(), None)
        assert world.core.closes == 1
    finally:
        world.close()


# -- a compiled cart's frame from its own memory (CartFrame) --------------------


class PresentingCanvas:
    presents_frames = True

    def frame_scratch(self, cf, gw, gh):
        return cf.scratch(2 * gw * gh)


class DirectColourCanvas(PresentingCanvas):
    """A P4's system canvas: it shows blit565's frames, not blit's."""
    presents_palette_frames = False


class FenceComp:
    def __init__(self, log):
        self.log = log

    def fold_fence(self):
        self.log.append(("fold_fence",))

    def snap_fence(self):
        self.log.append(("snap_fence",))

    def disarm_scale_fold(self):
        self.log.append(("disarm",))


def test_a_compiled_cart_takes_its_frames_where_the_canvas_shows_them(tmp_path):
    cart, _main = _compiled(tmp_path)
    world = _wasm_world()
    try:
        ws = FakeWs(project=_CartProject(cart))
        ws.sys_canvas = PresentingCanvas()
        run = world.mod.WasmRun(ws, make_ns(), None)
        assert ("take_frames", True, True) in world.core.calls
        assert world.core.verbs().index("take_frames") > world.core.verbs().index(
            "wasm_open")
        assert ws.run.cart_frame is run.frame
        assert (run.frame.w, run.frame.h) == (320, 240)
        assert len(bytes(run.frame.lut)) == 512
    finally:
        world.close()


def test_a_load_with_no_room_beside_the_frames_scratch_goes_without_it(tmp_path):
    """The scratch is made ahead of the load, from the same room: one that
    leaves the load short is given back before the module opens."""
    cart, _main = _compiled(tmp_path)
    for free, kept in ((400_000, True), (100_000, False)):
        world = _wasm_world()
        try:
            world.mod._moy_wasm.fit = lambda *a: (300_000, 40_000, free, free)
            held = []
            opened = world.core.wasm_open
            world.core.wasm_open = lambda *a: held.append(
                world.mod.CartFrame.made[-1]._scratch is not None) or opened(*a)
            real = world.mod._cart_frame
            world.mod.CartFrame.made = []
            world.mod._cart_frame = lambda w, h: world.mod.CartFrame.made.append(
                real(w, h)) or world.mod.CartFrame.made[-1]
            ws = FakeWs(project=_CartProject(cart))
            ws.sys_canvas = PresentingCanvas()
            run = world.mod.WasmRun(ws, make_ns(), None)
            assert held == [kept] and ws.run.cart_frame is run.frame
        finally:
            world.close()


def test_a_canvas_without_a_palette_resolve_takes_only_direct_colour(tmp_path):
    """A P4 shows blit565's frames from the cart's memory and leaves blit's
    to the blit: the binding is told which layouts it takes."""
    cart, _main = _compiled(tmp_path)
    world = _wasm_world()
    try:
        ws = FakeWs(project=_CartProject(cart))
        ws.sys_canvas = DirectColourCanvas()
        run = world.mod.WasmRun(ws, make_ns(), None)
        assert ("take_frames", True, False) in world.core.calls
        assert ws.run.cart_frame is run.frame
    finally:
        world.close()


def test_a_canvas_that_cannot_show_them_keeps_the_blit(tmp_path):
    cart, _main = _compiled(tmp_path)
    for canvas in (None, types.SimpleNamespace(presents_frames=False)):
        world = _wasm_world()
        try:
            ws = FakeWs(project=_CartProject(cart))
            if canvas is not None:
                ws.sys_canvas = canvas
            run = world.mod.WasmRun(ws, make_ns(), None)
            assert "take_frames" not in world.core.verbs()
            assert run.frame is None and getattr(ws.run, "cart_frame", None) is None
        finally:
            world.close()


def test_the_cart_frame_forwards_to_the_binding(tmp_path):
    world = _wasm_world()
    try:
        cf = world.mod.CartFrame(320, 240)
        world.core.owed_frame = view = memoryview(bytearray(320 * 240))
        world.core.owed_lut = bytes(range(256)) * 2
        assert cf.take() is view
        assert bytes(cf.lut) == bytes(range(256)) * 2
        cf.settle()
        kept = bytearray(8)
        cf.presented(kept, 5)
        assert world.core.calls[-2:] == [("frame_settle",),
                                         ("frame_presented", kept, 5)]
    finally:
        world.close()


def test_the_scratch_is_the_runs_and_freed_once_nothing_reads_it(tmp_path):
    """The frame fold's scratch is a BUF row of the glass (a SCRATCH, the
    kernel's): grown by replacing it, given back at the run's close only
    after every fence that could still be reading it."""
    import types
    world = _wasm_world()
    try:
        g = world.mod._glass
        cf = world.mod.CartFrame(320, 240)
        log = []
        cf.close(FenceComp(log))
        assert log == []                    # nothing taken: nothing to wait on
        a = cf.scratch(77440)
        ba = cf._scratch_b
        assert len(a) == 77440 and ba.live and ba.role == g.ROLE_SCRATCH
        assert cf.scratch(1000) is a        # big enough: the same buffer
        b = cf.scratch(154240)              # a blit565 frame wants more
        assert b is not a and len(b) == 154240 and not ba.live
        bb = cf._scratch_b
        del world.core.calls[:]
        cf.close(FenceComp(log))
        assert log == [("fold_fence",), ("snap_fence",), ("disarm",)]
        assert not bb.live
        # ...and the last frame shown went into the canvas before its copy
        # was let go: from here on the canvas is all that holds the game.
        assert world.core.calls == [("frame_settle",)]

        def refuse(n, role, owner=0):
            raise MemoryError
        world.mod._glass = types.SimpleNamespace(buf=refuse,
                                                 ROLE_SCRATCH=g.ROLE_SCRATCH,
                                                 ORIGIN_HEAP=g.ORIGIN_HEAP)
        assert cf.scratch(10) is None       # no PSRAM: the caller settles
        world.mod._glass = g
    finally:
        world.close()


def test_closing_the_run_lets_go_of_the_frame_before_the_console(tmp_path):
    cart, _main = _compiled(tmp_path)
    world = _wasm_world()
    try:
        ws = FakeWs(project=_CartProject(cart))
        ws.sys_canvas = PresentingCanvas()
        run = world.mod.WasmRun(ws, make_ns(), None)
        order = []
        run.frame.close = lambda comp: order.append(("frame", comp))
        ws.comp = "the compositor"
        real = world.core.close
        world.core.close = lambda: (order.append(("console",)), real())
        run.close()
        assert order == [("frame", "the compositor"), ("console",)]
        assert ws.run.cart_frame is None and run.frame is None
    finally:
        world.close()


def test_the_cart_frame_holds_the_rects_the_console_paints_over_it(tmp_path):
    world = _wasm_world()
    try:
        cf = world.mod.CartFrame(320, 240)
        for i in range(cf.MAX_PATCHES):
            assert cf.patch(10 * i, 5, 8, 4) is True
        assert cf.patch(0, 0, 1, 1) is False      # full: the painter settles
        assert list(cf.rects[:8]) == [0, 5, 8, 4, 10, 5, 8, 4]
        assert cf.nrects == cf.MAX_PATCHES
        cf.presented(bytearray(4), 0)
        assert cf.nrects == 0                     # a frame's rects are its own
    finally:
        world.close()


def test_a_settle_after_the_chip_keeps_the_chip(tmp_path):
    """The frame is written over the whole canvas; the rects the console had
    already painted over it keep their pixels."""
    world = _wasm_world()
    try:
        canvas = FakeCanvas(8, 4)
        canvas._buf[:] = bytes(range(64))
        written = bytes([0xEE] * 64)

        def settle():
            world.core.calls.append(("frame_settle",))
            canvas._buf[:] = written
        world.core.frame_settle = settle
        cf = world.mod.CartFrame(8, 4)
        cf.patch(6, 2, 4, 4)                       # clipped to the canvas
        cf.settle(canvas)
        want = bytearray(written)
        for row in (2, 3):
            a = 2 * (row * 8 + 6)
            want[a:a + 4] = bytes(range(64))[a:a + 4]
        assert bytes(canvas._buf) == bytes(want)
        assert cf.nrects == 0
        cf.settle(canvas)                          # no rects: a plain settle
        assert bytes(canvas._buf) == written
    finally:
        world.close()


def test_a_frame_the_cart_did_not_replace_is_shown_again_from_the_scratch(tmp_path):
    """No blit this frame, and the canvas still lacks the last frame shown:
    take() hands back that frame's copy in the scratch, so the flush shows it
    again rather than a canvas nothing wrote."""
    world = _wasm_world()
    try:
        cf = world.mod.CartFrame(4, 2)
        assert cf.take() is None                     # nothing owed, nothing shown
        world.core.owed_frame = memoryview(bytearray(16))
        assert len(cf.take()) == 16 and cf.fmt == 1  # a blit565 frame
        scr = cf.scratch(64)
        scr[5:21] = bytes(range(16))
        cf.presented(scr, 5)
        world.core.owed_frame = None
        world.core.kept = True
        again = cf.take()
        assert bytes(again) == bytes(range(16))
        world.core.kept = False                      # a verb wrote the canvas
        assert cf.take() is None
    finally:
        world.close()


# -- a WASI command (native/moy_wasm/moy_wasi.h) -----------------------------------


def _command_world(tmp_path, chips, answers, end=(0, None)):
    """A compiled command's cart and a glue whose moy_wasm.command_start
    answers `answers` in turn, logging each call's arguments, and whose run,
    once started, steps twice and ends with `end`."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    cart, _main = _compiled(tmp_path, chips=chips)
    world = _wasm_world()
    calls = []
    steps = [(-100, None), (-100, None), end]

    def command_start(*a):
        calls.append(a)
        return answers.pop(0)
    mod = sys.modules["moy_wasm"]
    mod.command_start = command_start
    mod.command_step = lambda max_ms: steps.pop(0)
    mod.command_stop = lambda: (130, None)
    world.mod._moy_wasm = mod
    return world, cart, calls


def test_a_command_runs_its_module_for_this_console_with_its_folders(tmp_path):
    import hashlib
    world, cart, calls = _command_world(tmp_path, ("esp32s3",), [(0, None)])
    try:
        rt = world.mod.WasmRuntime(FakeWs())
        assert rt.command(cart, ["cat", "x"], ["files", "files/docs"], 0, 30000) == (0, None)
        (path, sha, interp, unsigned_ok, argv, roots, bg, budget, run), = calls
        assert path == cart["path"] + "/main.esp32s3.f%s.aot" % format_version()
        main = open(cart["path"] + "/main.wasm", "rb").read()
        assert sha == hashlib.sha256(main).hexdigest() and interp is False
        assert unsigned_ok is False and argv == ("cat", "x")
        assert roots == "files\0files/docs\0" and (bg, budget, run) == (0, 30000, None)
    finally:
        world.close()


def test_a_command_with_no_module_or_a_refused_one_runs_on_the_interpreter(tmp_path):
    world, cart, calls = _command_world(tmp_path, (), [(0, None)], end=(3, None))
    try:
        rt = world.mod.WasmRuntime(FakeWs())
        assert rt.command(cart, ["probe"], ()) == (3, None)
        assert calls[0][:3] == (cart["path"] + "/main.wasm", None, True)
        assert calls[0][5] is None                  # no files at all
    finally:
        world.close()
    world, cart, calls = _command_world(
        tmp_path / "b", ("esp32s3",), [(-3, "refused: unsigned module"), (0, None)])
    try:
        assert world.mod.WasmRuntime(FakeWs()).command(cart, ["probe"]) == (0, None)
        assert [c[2] for c in calls] == [False, True]
    finally:
        world.close()


def test_a_foreground_command_is_a_job_in_steps(tmp_path):
    """The door's job contract (runtime/shell/sh_door.py): start leaves the
    run going in the foreground, step answers RUNNING until its end, cancel
    is Ctrl-C's."""
    world, cart, calls = _command_world(tmp_path, (), [(0, None), (0, None)], end=(7, None))
    try:
        rt = world.mod.WasmRuntime(FakeWs())
        assert rt.start(cart, ["probe", "sleep"], (), 42, 30000) == (0, None)
        assert calls[0][6:] == (0, 30000, None)     # the foreground: no bg pid
        assert [rt.step(42, 8) for _ in range(3)] == [
            (rt.RUNNING, None), (rt.RUNNING, None), (7, None)]
        assert rt.start(cart, ["probe"], (), 43, 30000) == (0, None)
        assert rt.cancel(43) == (130, None)
    finally:
        world.close()


def test_a_tampered_module_or_a_trap_is_never_retried(tmp_path):
    world, cart, calls = _command_world(tmp_path / "ref", ("esp32s3",),
                                        [(-3, "refused: bad signature")])
    try:
        assert world.mod.WasmRuntime(FakeWs()).command(cart, ["probe"]) == (
            -3, "refused: bad signature")
        assert len(calls) == 1
    finally:
        world.close()
    world, cart, calls = _command_world(tmp_path / "unr", ("esp32s3",), [(0, None)],
                                        end=(-1, "unreachable"))
    try:
        assert world.mod.WasmRuntime(FakeWs()).command(cart, ["probe"]) == (-1, "unreachable")
        assert len(calls) == 1
    finally:
        world.close()


def test_an_engine_with_no_services_refuses_one_and_the_scheduler_says_so(tmp_path):
    """The browser's engine (native/moy_wasm_web) runs commands and no
    services: `service` answers the refusal, never an AttributeError, and
    the scheduler ends the service's row with it."""
    from runtime import scheduler as S
    world, cart, _calls = _command_world(tmp_path, (), [])
    try:
        assert not hasattr(world.mod._moy_wasm, "service_start")
        world.mod._moy_wasm.mem = lambda: (1 << 20, 1 << 20, 0, 0, 0)
        rt = world.mod.WasmRuntime(FakeWs())
        why = "a wasm service does not run on this console"
        assert rt.service(cart, 9) == why
        ws = FakeWs()
        ws.runtimes = {"wasm": rt}
        p = S.Proc(77, S.SERVICE, "svc", cart)
        assert S.CompiledServices(S.SCHED).start(p, ws, cart, "wasm") is None
        assert p.state == S.EXITED and p.rt is None
    finally:
        del world.mod._moy_wasm.mem
        world.close()


def test_a_wasi_service_starts_on_its_module_and_is_reaped_through_the_engine(tmp_path):
    """The scheduler's compiled-service contract
    (runtime/system/sched_compiled.py, COMPILED SERVICES) over moy_wasm's service_*, which every board's engine
    has: the module for this console where the cart carries one, main.wasm
    on the interpreter where it is refused."""
    world, cart, _calls = _command_world(tmp_path, ("esp32s3",), [])
    try:
        mod = world.mod._moy_wasm
        rt = world.mod.WasmRuntime(FakeWs())
        starts = []
        answers = ["refused: unsigned module", None]

        def service_start(*a):
            starts.append(a)
            return answers.pop(0)
        mod.service_start = service_start
        mod.service_stop = lambda pid: 0
        mod.service_reap = lambda: [(9, 7)]
        mod.service_info = lambda pid: (65536, 120)
        assert rt.service(cart, 9, run=b"grant") is None
        assert [a[2] for a in starts] == [False, True]          # its module, then main.wasm
        assert starts[1][0] == cart["path"] + "/main.wasm" and starts[1][4:] == (9, cart.get("id") or "", b"grant")
        assert rt.figures(9) == (65536, 120) and rt.reap() == [(9, 7)] and rt.stop(9) == 0
        starts.clear()
        answers[:] = ["refused: bad signature"]
        assert rt.service(cart, 10) == "refused: bad signature"
        assert len(starts) == 1                                  # tamper evidence: never retried
    finally:
        for name in ("service_start", "service_stop", "service_reap", "service_info"):
            if hasattr(world.mod._moy_wasm, name):
                delattr(world.mod._moy_wasm, name)
        world.close()
