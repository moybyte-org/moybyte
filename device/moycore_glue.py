# Map (grep -n a name to jump there):
#   reserve_p8_memory     take the PICO-8 buffers while the heap is whole
#   MoycoreRun            one Lua cart run under moycore
#   -- the compiled cart  aot_path, wasm_head, missing_imports, CartFrame, SlotFrame, WasmRun
#   aot_path              where a cart's compiled module for a chip lives
#   missing_imports       what a module imports that this console's table cannot link
#   wasm_exports          the names a module exports
#   CartFrame             a compiled cart's frame on its way to the glass
#   SlotFrame             a native game's frame on its way to the glass, as a CartFrame
#   WasmRun               one compiled cart run
#   LuaRuntime            ws.runtimes["lua"]
#   make_moycore_runtime  the Lua runtime factory
#   WasmRuntime           ws.runtimes["wasm"]
#   make_wasm_runtime     the compiled-cart runtime, or None
#   make_runtimes         every runtime this image has
"""The host half of moycore (stage 2): what the frame loop does around tick().

`MoycoreRun` registers nothing per verb: libmoy's own binding installs the
whole verb table as C functions. Around the tick there are three jobs --

  * REFRESH the input snapshot before the tick: buttons, time, the pointer and
    the last typed key in one `array("i")`, so the cart's btn() is an array
    read on the C side of the wall, however many times it asks.
  * PLAY the audio queue after it, into the run's kernel session, in the
    queue's order.
  * PERSIST pmem at boundaries.

The first two are the kernel's Player's (native/moy_play/moy_play.c) once
`play_begin` hands it the run: `play_frame` is then one call a frame, and
only the pointer, the framebuffer swap, quit and the view stay here. A run
the Player does not take (a lockstep match, an input that is no kernel
table) ticks through `_update`, which does both in Python (lua_ext's
snap_shared and drain_audio). PERSIST is here either way: the C side owns
256 int32 slots with a dirty flag, which is the shape the device already
deferred to (#66) -- RAM during play, written at exit, crash capture,
workspace swap and the periodic frame-boundary save.

Everything else the shell needs from a run -- `init`/`update`/`draw`/`close` --
has the shape every runtime exposes, so `Player` needs no branch beyond
asking for `play_begin`.

EVERY Lua cart runs here. moybyte's superset verbs (scenes,
flags, the batch forms) are not in libmoy's table, so they are REGISTERED on
top of it as trampolines back to the same `make_api` closures they always had
-- `moycore.register()` between `run_begin` and `load`, which is the window a
cart needs because it captures its globals into locals as it executes.

The OBJECT-valued ones (make_layer/draw_layer/image) cannot be registered at
all: a trampoline marshals scalars and tuples, so a Layer comes back as
"unsupported value". They take the same route they take under moy_lua --
int-handle functions on this side, Lua wrappers on that side -- and the route
is literally the same code (`moy_lua_glue.install_handles` +
`run_prelude`, through `moycore.exec` before the cart loads), because
two copies of a wrapper is how the two runtimes would start drifting.

That is a correction, and worth stating plainly: the first version read "layers
stay Python-side" as "carts using layers keep the old runtime", which left TWO
Lua cart runtimes on the device, both implementing the spec verbs. A cart
needing a Python-backed make_layer does not need a second engine -- it needs
one engine that can hold a Python-backed verb. So `supports()` is gone with the
split it justified.
"""

from array import array

from lua_ext import (run_prelude, MOY_BUTTONS, cart_chunks,
                     LIBMOY_VERBS, NOT_REGISTRABLE, NATIVE_NAMES, ROLE_NAMES,
                     install_handles, end_handles, put_scenes, put_wasm_media,
                     wasm_exts, layer_restore,
                     layer_restore_end,
                     snap_slots, audio_ops, snap_shared, run_room, run_face, sync_view,
                     drain_audio, cfg_blob, wants_layout)
from moy_input import pointer_state
from moy_store_base import SPRITES_NAME

try:
    import moycore as _moycore
except ImportError:                  # a build without the module
    _moycore = None

try:
    import moy_wasm as _moy_wasm         # the compiled cart's engine
except ImportError:                      # a build without it: no wasm runtime
    _moy_wasm = None

try:
    import moy_play as _moy_play         # the kernel's Player: the run's frame
except ImportError:
    _moy_play = None

# The cart's clock: ms since the Player's stamp, which snap_shared writes into
# the snapshot's time slot -- the base libmoy's time() adds the milliseconds
# inside the tick to (modmoycore.c's h_time_ms).
try:
    import moy_glass as _glass           # the frame fold's scratch is a BUF row
except ImportError:                      # host tests: the ctypes binding
    from runtime import glass_binding as _glass

from ticks import _since_ms
from app_perms import run_admits_unsigned

# What NOT to register on top of libmoy's table -- LIBMOY_VERBS (the names
# libmoy's own binding installs) and NOT_REGISTRABLE (ours, each excluded for
# its own reason) -- is imported above from lua_ext, with the full rationale
# beside the declaration there. So is the MOY_BUTTONS bit order.
#
# Read lua_ext's note (the d-pad incident) before duplicating any of them
# back here.


_P8_BUFFERS = []

# The machine's memory and its 0x4300 ROM snapshot, in bytes.
_P8_MEM, _P8_ROM = 65536, 0x4300


def _p8_pair():
    """The PICO-8 machine's memory and ROM snapshot as two BUFS blocks
    (`moy_mem.buf`, memory_budget.md decision 8), or [] when the ledger
    cannot give them. The machine is OPTIONAL (moy.h: a host that does not
    open it offers no __moy_p8 globals, and the port shim keeps its Lua for
    exactly that), so a refusal runs the slower port rather than failing the
    cart, and says so on the console's log."""
    import moy_mem
    pair = []
    try:
        pair.append(moy_mem.buf(_P8_MEM))
        pair.append(moy_mem.buf(_P8_ROM))
    except MemoryError as exc:
        for b in pair:
            moy_mem.free(b)
        print("Moybyte p8 machine REFUSED, this run is the slower port:", exc)
        return []
    return pair


def _p8_buffers():
    """The reserved pair, taken once and held for the session; [] while the
    ledger cannot give it, asked again at the next run."""
    if not _P8_BUFFERS:
        _P8_BUFFERS.extend(_p8_pair())
    return _P8_BUFFERS


_P8_HOLDER = [None]     # the run the reserved pair is lent to


def _p8_for(run):
    """The machine's buffers for `run`: the reserved pair while no open run
    holds it, else a pair of its own that the run gives back at its close
    (two p8 runs at once must not share a machine), or [] when the ledger
    cannot give one."""
    held = _P8_HOLDER[0]
    if held is None or not held._h:
        bufs = _p8_buffers()
        if bufs:
            _P8_HOLDER[0] = run
        return bufs
    run._p8_own = _p8_pair()
    return run._p8_own


def _p8_give(run):
    """A run's own pair back to the ledger, at its close."""
    own = getattr(run, "_p8_own", None)
    run._p8_own = None
    if own:
        import moy_mem
        for b in own:
            moy_mem.free(b)


def reserve_p8_memory():
    """Take the PICO-8 machine's buffers NOW, while the heap is still whole.

    Called from device_boot ahead of the cart-store scan: 81KB held for the
    whole session is the price of a port running at C speed on every board.
    True when the machine is provisioned; False on a build with no moycore or
    no room even at boot, in which case first-run allocation stays the
    fallback."""
    if _moycore is None or not hasattr(_moycore, "p8_memory"):
        return False
    return bool(_p8_buffers())


def _run_flags(project):
    """The run's own tile flags (`ProjectStore.play_world`); a harness's bare
    project carries only `flags`."""
    if project is None:
        return None
    fl = getattr(project, "play_flags", None)
    return fl if fl is not None else getattr(project, "flags", None)



def _lua_files(ws, project):
    """The Lua run's files (moy-spec SPEC.md 9.1, native/moycore/
    moycore_files.h): the cart's folder and its "writable" entries, the store
    a compiled run's are kept in. A run with no folder (a harness's bare
    project) holds none: its file verbs answer as a host with no store."""
    to = getattr(_moycore, "lua_files", None)
    cart = getattr(project, "cart", None) or getattr(ws, "cart", None) or {}
    path = cart.get("path") if hasattr(cart, "get") else None
    if to is None or not path:
        return
    writable = cart.get("writable") or ()
    to(path, "\0".join(writable) if writable else None)


# The internal SRAM the Lua heap leaves free (KB) in a run whose cart may
# bring the radio up while it plays (the "multiplayer" permission: a `net`
# port of `moybyte.dev_open`, runtime/system/dev_handles.py). The radio's
# start takes its buffers from internal SRAM, which a Lua heap grown to a
# board's lowered floor (the T-Deck's 24 KB, its moy_runtime) has taken: the
# port's open then fails with ESP_ERR_NO_MEM. A run whose radio is already up
# (a match's) needs no room kept. A run that starts while a station plays
# keeps the same room: the stream's connection and the WiFi driver's receive
# buffers take internal SRAM through every frame (#81). It is the S3s' SRAM
# floor and the radio's row together (native/moy_play/moy_play.h, THE SRAM
# BUDGET), so the station's start is admitted.
RADIO_FLOOR_KB = 76


def _station_plays():
    try:
        import devices
    except ImportError:
        return False
    media = devices.api("media")
    return media is not None and bool(media.running())


def _radio_room(ws):
    """Raise the Lua heap's SRAM floor to RADIO_FLOOR_KB for a run that may
    start the radio or starts beside a playing station: the floor (KB) its
    end puts back (`_put_floor`), or None where the run leaves the floor as
    it is."""
    has = getattr(ws, "cart_has_perm", None)
    report = getattr(_moycore, "sram_report", None)
    if has is None or report is None:
        return None
    if not _station_plays():
        if not has("multiplayer"):
            return None
        link = getattr(ws, "link", None)
        if link is not None and link.active:
            return None
    rep = report()
    if rep is None or rep[2] >= RADIO_FLOOR_KB * 1024:
        return None
    _moycore.set_sram_floor(RADIO_FLOOR_KB)
    return rep[2] // 1024


def _put_floor(kb):
    if kb is not None:
        _moycore.set_sram_floor(kb)


def _sheet_of(project):
    """The sheet run_begin takes for `project`'s run: SHEET_OWN, one of the
    run's own out of this heap, where nothing has read the sheet yet
    (`ProjectStore.defer_sheet`) and the run can fill it itself (`_sheet_file`:
    a cart with no sprites, or one whose sprites are its folder's file), else
    its sheet's pixels, or None for none."""
    if project is None:
        return None
    later = getattr(project, "sheet_deferred", None)
    cart = getattr(project, "cart", None) or {}
    if (later is not None and later() and hasattr(_moycore, "SHEET_OWN")
            and (cart.get("path") or not cart.get("sprites"))):
        return _moycore.SHEET_OWN
    return getattr(getattr(project, "sheet", None), "pix", None)


def _sheet_file(project, h, pix):
    """Run `h`'s own sheet (`pix` SHEET_OWN) filled from its cart's sprite
    file, decoded in C (moycore.sheet_file): no file leaves it blank."""
    path = (getattr(project, "cart", None) or {}).get("path") if project is not None else None
    if isinstance(pix, int) and path:
        _moycore.sheet_file(h, path + "/" + SPRITES_NAME)


def _sheet_adopt(project, h, pix):
    """Run `h` on `project`'s sheet from its first read on, where the run was
    begun with a sheet of its own (`pix` SHEET_OWN): an Editor that opens it
    edits what the run draws, as with a sheet built at the launch. The
    project whose hook it set, else None; `_sheet_drop` takes it back."""
    if not isinstance(pix, int):
        return None
    project.on_sheet = lambda sheet: _moycore.sheet_adopt(h, sheet.pix)
    return project


def _sheet_drop(project):
    if project is not None:
        project.on_sheet = None


def _pmem_to(pmem):
    """Whether the run saves its own pmem while it plays, from the frame it
    ends with (native/moycore/moycore_run.h): a cart whose pmem the console
    persists (`Pmem.path`), on a module whose library links the saver."""
    to = getattr(_moycore, "pmem_to", None)
    path = getattr(pmem, "path", None) if pmem is not None else None
    return bool(to is not None and path and to(path))

# The arrays a closed run handed run_begin (its snapshot, audio queue and
# pmem image), kept for the next run: a launch while they lie here makes none.
_SPARE = []


def _run_arrays():
    """(snap, aq, pmem_img) for a run, zeroed: the spare ones, else new."""
    if _SPARE:
        arrs = _SPARE.pop()
        for a in arrs:
            for i in range(len(a)):
                a[i] = 0
        return arrs
    return (array("i", bytearray(4 * _moycore.SNAP_LEN)),
            array("i", bytearray(4 * (1 + _moycore.AQ_SLOTS * MoycoreRun.AUDIO_MAX))),
            array("i", bytearray(4 * 256)))

def _give_arrays(run):
    """The run's arrays back for the next run, once its console is closed:
    by its close, or by a start that failed after it took them."""
    if not _SPARE:
        _SPARE.append((run.snap, run.aq, run.pmem_img))


class MoycoreRun:
    """One cart run under moycore. Same shape as LuaCartRun."""

    # How much audio a single frame may queue before the rest is dropped. The
    # C side caps it too; this mirrors the constant so the array is the right
    # size rather than merely big.
    AUDIO_MAX = 32

    _h = 0             # the run's row (run_begin's handle), 0 once closed
    _floor = None      # the SRAM floor its close puts back (_radio_room)
    pmem_saves = False # it saves its pmem while it plays (_pmem_to)

    def __init__(self, ws, ns, src):
        if _moycore is None:
            raise RuntimeError("moycore is not in this build")
        self.ws = ws
        self.ns = ns
        self._dt = 0.0
        canvas = ws.run.canvas
        project = ws.run.project
        sheet_pix = _sheet_of(project)
        # the run's own map (`ProjectStore.play_world`); a harness's bare
        # project carries only `tilemap`
        tilemap = (getattr(project, "play_map", None) or getattr(project, "tilemap", None)
                   if project is not None else None)
        # SPEC.md 3.5 tile flags. Unlike the sheet and the map this crosses as a
        # COPY (run_begin memcpys 512 bytes into the console's own table), so a
        # cart's fset writes are the C table's, not this bytearray's -- which is
        # right: they are run state, and nothing persists them. An Editor flag
        # edit reaches the table at the next frame (`flag_xor`).
        flags = _run_flags(project)

        # Slot numbers bound ONCE: every one of these was a module attribute
        # lookup per frame in _refresh.
        self._I_BTN = _moycore.SNAP_BTN
        self._I_BTNP = _moycore.SNAP_BTNP
        # The slots and op codes lua_ext's shared bodies take, resolved once --
        # the same reason the SNAP_* lookups above are bound at construction.
        self._I_SNAP = snap_slots(_moycore)
        self._aq_ops = audio_ops(_moycore)
        self._touch_out = [0, 0, 0, 0]   # reused; see moy_input.pointer_state
        self._masks = [0, 0]             # reused: button_masks' answer
        self._mask_inp = None            # the input _mask_ok answers for
        self._mask_ok = False
        self._split_us = array("i", bytearray(8))   # reused: tick_split's
        self._split = [0.0, 0.0]         # reused: frame_split's answer
        self._I_QUIT = _moycore.SNAP_QUIT
        self._I_TEXT = _moycore.SNAP_TEXTMODE
        self._I_KEY = _moycore.SNAP_KEY
        self.snap, self.aq, self.pmem_img = _run_arrays()

        pmem = getattr(ws.run.project, "pmem", None)
        if pmem is not None:
            cells = getattr(pmem, "cells", None)
            if cells is not None:
                for i in range(min(256, len(cells))):
                    self.pmem_img[i] = int(cells[i])

        # The wire table: what an index looks like in THIS canvas's buffer.
        # Read from the canvas rather than assumed, for the same reason
        # web_boot reports it to the page -- device_canvas picks canonical or
        # byte-swapped RGB565 from the panel it is talking to.
        # THIS CANVAS's table, not the module constant. They are the same object
        # until a cart ships its own palette (SPEC.md 3.1), at which point the
        # canvas holds a private one -- and reading the constant here would draw
        # every Lua verb in stock MOY64 while the Python verbs on the same canvas
        # honoured the cart's. Cart palettes only started working on device at
        # all in 096c492; this is the half of it the Lua path needs.
        wire = getattr(canvas, "_wire", None)
        if wire is None:
            try:
                import device_canvas
                wire = device_canvas._PAL565_WIRE_BUF
            except Exception:  # noqa: BLE001 -- no table: libmoy uses the spec palette
                wire = None

        cfg = cfg_blob(ns.get("_moy_cfg") if hasattr(ns, "get") else None) or None
        # The PICO-8 machine's memory (moy-spec libmoy moy_p8.c), BUFS blocks
        # handed over like the framebuffer. Taken once; moycore reseeds it
        # per run.
        if hasattr(_moycore, "p8_memory"):
            bufs = _p8_for(self)
            if bufs:
                _moycore.p8_memory(*bufs)
            else:
                _moycore.p8_memory(None, None)      # no machine this run

        # The cart's scripts: a cart in a folder hands the run its folder,
        # and the run's C reads them there in its manifest's order, each
        # installed chunk in place (native/moy_play/moy_play.h, THE SCRIPTS)
        # -- the run_begin below resolves them, before its state is made, so
        # the state holds the images of those in the code area. A run with
        # no folder (a script, a harness's bare project) hands its text.
        # `_moy_pre` (the UI tree's layer) loads ahead of either.
        cart = getattr(project, "cart", None) or {}
        folder = cart.get("path") if hasattr(cart, "get") else None
        chunks = cart_chunks(ns, None if folder else src)
        # Only a game's VM takes internal SRAM: the speed lever the
        # SRAM-first allocator is (moycore_lua.c, THE BOUND) is its frame's,
        # and an app's, a tool's, a script's or a wallpaper's VM is in PSRAM.
        cap_next = getattr(_moycore, "sram_cap_next", None)
        if cap_next is not None:
            cap_next(None if cart.get("type", "game") == "game" else 0)
        try:
            self._h = _moycore.run_begin(
                canvas._buf, canvas.w, canvas.h, wire,
                sheet_pix,
                getattr(tilemap, "cells", None),
                getattr(tilemap, "w", 0) or 0, getattr(tilemap, "h", 0) or 0,
                self.snap, self.aq, self.pmem_img, cfg, flags, True,
                ns.get("_moy_app") if hasattr(ns, "get") else None, folder)
        except BaseException:
            _give_arrays(self)
            raise
        self.pmem_saves = _pmem_to(pmem)
        _sheet_file(project, self._h, sheet_pix)
        self._sheet_hook = _sheet_adopt(project, self._h, sheet_pix)
        _lua_files(ws, project)
        # The superset, on top of libmoy's table and BEFORE the cart runs.
        # Anything callable in the namespace that libmoy did not already
        # install: registering a name libmoy owns would shadow the C verb with
        # a trampoline, which is the opposite of the point.
        try:
            for name in ns:
                if (name not in LIBMOY_VERBS and name not in NOT_REGISTRABLE
                        and name not in NATIVE_NAMES and name not in ROLE_NAMES
                        and callable(ns[name])):
                    _moycore.register(name, ns[name])
            # The object-valued verbs are the prelude's Lua over the run's C:
            # the layers, paint images and scenes are the run's own
            # (moycore_lua.c, moycore_scene.h), their texts handed over once,
            # here, so nothing of them crosses after. Only the editor handle
            # stays a Python registry, beside the app names that read the
            # Python face's tables (lua_ext.install_handles).
            imgs = ns.get("_moy_images") if hasattr(ns, "get") else None
            for name in (imgs or ()):
                blob = imgs[name]
                if isinstance(blob, (str, bytes, tuple)):
                    _moycore.image_put(name, blob)
            put_scenes(ns, _moycore.scene_put)
            self._pins = install_handles(ns, _moycore.register, self.call)
            pid = ns.get("_moy_pid") if hasattr(ns, "get") else None
            if pid:
                # The run's `moybyte` table, its wakes the kernel's under
                # its process (native/moycore/moycore_moybyte.h).
                err = _moycore.own(pid)
                if err:
                    raise RuntimeError(err)
            if hasattr(_moycore, "layer_restore"):
                layer_restore(_moycore.layer_restore, canvas, self)
            err = run_prelude(_moycore.exec)
            if err:
                raise RuntimeError(err)
            # The namespace's OWN prelude, if it brought one (the text console's
            # `print`/`input` binding -- runtime/apps/text_console.py's).
            # A string, so the registration loop above skipped it.
            extra = ns.get("_moy_prelude")
            if extra:
                err = _moycore.exec(extra, "prelude")
                if err:
                    raise RuntimeError(err)
        except Exception:  # noqa: BLE001 -- a bad verb must not strand the VM
            _moycore.close()
            _give_arrays(self)
            layer_restore_end(canvas, self)
            raise
        # The cart's scripts in one call: main keeps the "@cart" name, so a runtime error in it renders `cart:12:`
        # -- what player_fit._lua_cart_line parses for the crash-to-code panel
        # (#24) -- and load() is where the verb profiler arms, ahead of the
        # first chunk rather than after a shim that already captured its verbs.
        lay = ns.get("_moy_layout") if hasattr(ns, "get") else None
        err = _moycore.load(chunks, lay)
        if err:
            try:
                end_handles(self._pins)
                _moycore.close()
                _give_arrays(self)
                layer_restore_end(canvas, self)
            finally:
                raise RuntimeError(err)

        self.snap[_moycore.SNAP_PLAYERS] = 1   # refreshed every frame by _refresh
        self._view = None
        self._sync_view()          # a view declared in _init must land now
        # init already ran inside load (libmoy's moy_lua_init), after
        # `_layout` where the Player gave its arguments, so the Player's
        # `lua.init()` step has nothing left to do.
        self.init = None
        self.layout = self._relayout if lay is not None else None
        self.update = self._update
        # Present but empty: tick() already drew. A None draw would change the
        # shape every other runtime presents, which the Player and its tests
        # both read.
        self.draw = self._draw_noop

    # -- the frame ----------------------------------------------------------

    def _refresh(self):
        """Fill the snapshot the tick will read. Runs before EVERY frame, so
        what it costs is what every Lua cart pays before its own code starts.

        It cost ~1ms on the S3 and that was visible on glass: the Bench twins'
        FLOOR phase (the console's own frame, cart doing nothing) read 18ms for
        Python and 19ms for Lua, and the whole game-scene gap was this, not the
        scene. Which is the wrong way round for the glue whose entire job is to
        stop a cart making per-frame Python calls -- moycore deleted hundreds of
        crossings from the cart and this function put thirty back.

        What went: sixteen held/pressed calls (~6.35us each on that board --
        `CALIB call4=635us/100`) became ONE `button_masks()`; an `import`
        statement that ran every frame moved to module scope; and the SNAP_*
        slot numbers are bound once at construction instead of being looked up
        on the module object a dozen times a frame."""
        s = self.snap
        inp = self.ws.input
        if inp is not self._mask_inp:
            # Asked once per input object: a getattr that finds the method
            # hands back a new bound method, and this runs every frame.
            self._mask_inp = inp
            self._mask_ok = getattr(inp, "button_masks", None) is not None
        if not self._mask_ok:
            # The guard is BACK, and the reason is worth keeping: it was removed
            # on the argument that every tier builds the real input table,
            # which was wrong for an input this file had never heard of, and
            # removing it dropped a Lua cart into the crash-to-code editor
            # with `no attribute button_masks`. One getattr per input object is
            # cheap insurance.
            #
            # The fallback walks MOY_BUTTONS too. It used to carry its own copy
            # of the order, which made it the fourth in the tree and -- because
            # it was the copy that happened to be RIGHT -- meant the slow path
            # and the fast path disagreed about which button the kid pressed.
            held = pressed = 0
            for i, name in enumerate(MOY_BUTTONS):
                if inp.held(name):
                    held |= 1 << i
                if inp.pressed(name):
                    pressed |= 1 << i
        else:
            held, pressed = inp.button_masks(MOY_BUTTONS, None, self._masks)
        s[self._I_BTN] = held
        s[self._I_BTNP] = pressed
        snap_shared(s, inp, self.ws.run.cart_start_ms, self._I_SNAP, pointer_state,
                    self._touch_out, _since_ms,
                    run_face(self.ws),
                    run_room(self.ws.run), getattr(self.ws.run, "slots", None))
        s[self._I_KEY] = int(getattr(inp, "last_key", 0) or 0)

    def _sync_view(self):
        self._view = sync_view(self.ws, _moycore.view(), self._view)

    def _drain_audio(self):
        # The generator lives one call down: a function holding one closes over
        # its locals in cells made on EVERY call, and this is asked every frame
        # while the queue is almost always empty.
        n = self.aq[0]
        if n > 0:
            self.aq[0] = 0
            self._drain_queued(n)

    def _drain_queued(self, n):
        aq = self.aq
        slots = _moycore.AQ_SLOTS
        drain_audio(self.ws.run.audio, self._aq_ops,
                    ((aq[1 + i * slots], aq[2 + i * slots], aq[3 + i * slots])
                     for i in range(n)))

    def _relayout(self, w, h, fs):
        """A responsive app's surface changed: its `_layout(w, h, fs)`, a Lua
        cart's global or a compiled cart's export, where it defines one
        (docs/app_api_v1.md §3)."""
        _moycore.use(self._h)
        err = _moycore.layout(w, h, fs)
        if isinstance(err, str):
            raise RuntimeError(err)

    def _draw_noop(self):
        return None

    def frame_split(self):
        """[update_ms, draw_ms] for the last tick, or None. The list is the
        run's own, rewritten by the next call: the Player asks after every tick.

        The loop times `update()` and `draw()` to get its logic/render split,
        and both of those happen inside our update() -- so without this the
        diag reads `logic = the whole cart frame, render = 0`. Every per-cart
        number recorded since #67 is a logic/render pair, so the lump does not
        merely lose detail: compared against them it reads as a doubling of
        logic that never happened. The C side still has the halves; this is how
        they get back. A build whose module predates tick_split reports None
        and the loop keeps its own timing, which is wrong in the old way rather
        than crashing.
        """
        if not hasattr(_moycore, "tick_split"):
            return None
        us = _moycore.tick_split(self._split_us)
        out = self._split
        out[0] = us[0] / 1000.0
        out[1] = us[1] / 1000.0
        return out

    # The Player's scheduler (#217) clears this for a logic-only tick. A module
    # built before `tick` took the flag draws every tick, which is the fused
    # frame it always ran -- the divisor then saves the composite and flush
    # on those frames, and not the cart's own drawing.
    draw_next = True
    _tick_draw = None

    def _update(self, dt):
        """The whole cart frame. `draw` is None because this already drew: the
        C loop runs _update and _draw back to back, which is the point."""
        self._refresh()
        _moycore.use(self._h)
        # A tier that swaps framebuffers per frame (the P4's ping-pong, the
        # T-Deck's bounce) must re-point the canvas, exactly as
        # DeviceCanvas.sync_back does for the Python lanes.
        buf = self.ws.run.canvas._buf
        if buf is not self._last_buf():
            _moycore.retarget(buf)
            self._buf = buf
        td = self._tick_draw
        if td is None:
            td = MoycoreRun._tick_draw = bool(getattr(_moycore, "TICK_DRAW", 0))
        err = _moycore.tick(dt, self.draw_next) if td else _moycore.tick(dt)
        # A LUA cart ends itself the same way a Python one does. libmoy's quit()
        # is a host callback that sets SNAP_QUIT (h_quit), and nothing read it:
        # the flag was written on every tier and translated on none, so `quit()`
        # was a no-op for every Lua cart. Route it into the flag the Player already honours
        # after _update (player.tick), and clear the slot so one quit is one
        # exit.
        if self.snap[self._I_QUIT]:
            self.snap[self._I_QUIT] = 0
            inp = getattr(self.ws, "input", None)
            if inp is not None:
                inp.cart_quit = True
        self._sync_textmode()
        self._sync_view()
        self._drain_audio()
        if err:
            raise RuntimeError(err)

    _buf = None

    def flag_xor(self, n, mask):
        """An Editor flag edit into the run's own table
        (`ProjectStore.flag_edits`); a module built without it drops it."""
        fx = getattr(_moycore, "flag_xor", None)
        if fx is not None and _moycore.use(self._h):
            fx(n, mask)

    def _last_buf(self):
        return self._buf

    # -- the frame in C (native/moy_play) -------------------------------------

    _run = 0

    def play_begin(self, run, tick):
        """Hand this run's frame to the kernel's Player, which launched `run`
        before this runtime loaded (`Pace.launch`): `bind` gives
        it the console's input table, the cart's audio session and the Tick a
        paced run notes its costs into (None: unpaced), `open` checks the
        runtime the constructor opened. Returns `play_frame`, which the Player
        calls in place of its per-tick `update`; None where there is no Player
        in the image or an input that is no kernel table -- the run then
        ticks through `update` as before. Either way the run is this one's
        from here, ended at its close: its loans live as long as the runtime."""
        if _moy_play is None or not run:
            return None
        self._run = run
        try:
            au = self.ws.run.audio
            _moy_play.bind(run, self.ws.input, int(getattr(au, "h", 0) or 0), tick)
            _moy_play.open(run)
        except (RuntimeError, TypeError) as exc:
            print("PLAY bind:", exc)
            return None
        return self.play_frame

    def play_frame(self, n, dt, draw):
        """`n` ticks of `dt` in C, the last drawing when `draw`: the snapshot
        from the input table, the cart's frame, its audio into the session.
        What stays here is what the console knows and C does not yet: the
        framebuffer a swapping tier re-points, the pointer in the cart's
        coordinates, the quit flag the Player honours and the view the WM
        composites from."""
        ws = self.ws
        inp = ws.input
        buf = ws.run.canvas._buf
        _moycore.use(self._h)
        if buf is not self._buf:
            _moycore.retarget(buf)
            self._buf = buf
        out = self._touch_out
        try:
            pointer_state(inp, out)
            x, y, st = int(out[0]), int(out[1]), int(out[2])
        except Exception:  # noqa: BLE001 -- no pointer this frame, not a dead cart
            x = y = st = 0
        rows = getattr(inp, "game_contacts", None)
        bits = _moy_play.frame(self._run, n, dt, draw, x, y, st,
                               run_face(ws),
                               run_room(ws.run),
                               rows or (), getattr(inp, "game_contacts_n", 0) if rows else 0)
        if bits:
            if bits & _moy_play.QUIT:
                inp.cart_quit = True
            if bits & _moy_play.VIEW:
                self._sync_view()
        self._sync_textmode()

    _textmode = 0                       # the SNAP_TEXTMODE last put on the input

    def _sync_textmode(self):
        """The cart's `textmode()` (libmoy's host callback writes
        SNAP_TEXTMODE) on its run as it changes, as a Python cart's writes
        it: the keyboard's mode follows (`AppFace.typing`)."""
        t = self.snap[self._I_TEXT]
        if t != self._textmode:
            self._textmode = t
            self.ws.run.textmode = bool(t)

    def mute(self, on):
        """A run held aside (runtime/shell/procs.py) reads no input while
        `on`: its frames' snapshot has no buttons, key or pointer."""
        if self._run and _moy_play is not None:
            try:
                _moy_play.mute(self._run, on)
            except (RuntimeError, AttributeError):
                pass

    # -- exit ---------------------------------------------------------------

    def flush_pmem(self):
        """Write the C-side pmem image back into the console's Pmem, if it
        moved. Called at the same boundaries the deferred save already uses."""
        if _moycore is None or not _moycore.use(self._h) or not _moycore.active():
            return False
        if not _moycore.pmem_image(self.pmem_img):
            return False
        pmem = getattr(self.ws.run.project, "pmem", None)
        if pmem is None:
            return False
        cell = getattr(pmem, "cell", None)
        if cell is None:
            return False
        for i in range(256):
            try:
                cell(i, int(self.pmem_img[i]))
            except Exception:  # noqa: BLE001
                break
        return True

    # -- probes: what a harness asks the run's state (the parity suites) ------

    def get_global(self, name):
        """A cart global as a number or a string, or None."""
        if _moycore is None or not _moycore.use(self._h):
            return None
        return _moycore.get_global(name)

    def get_global_len(self, name):
        """The length of a table global, or None (a module that cannot say)."""
        f = getattr(_moycore, "get_global_len", None)
        return f(name) if f is not None and _moycore.use(self._h) else None

    def exec(self, src, name="probe"):
        """Run a chunk in the cart's state: None, or the error text."""
        if not _moycore.use(self._h):
            return "the run has closed"
        return _moycore.exec(src, name)

    def call(self, fn, args):
        """The state's global `fn` called with the values of `args`, a JSON
        array: None, or the error text."""
        if not _moycore.use(self._h):
            return "the run has closed"
        return _moycore.call(fn, args)

    def heap(self):
        """The run's Lua heap in bytes, Lua's own count, or None: a run with
        no VM, or one that has closed."""
        f = getattr(_moycore, "heap", None)
        return f(self._h) if f is not None and self._h else None

    def close(self):
        # The hooks go with the state: the Player and its tests read
        # `update is None` as "this run is over".
        self.update = None
        self.draw = None
        try:
            self.flush_pmem()
        finally:
            # Drop the handle registries: they are what PIN the run's layers
            # and images, and a layer is a full-canvas allocation; its wakes
            # end with it.
            end_handles(self._pins)
            self._pins = None
            if _moycore is not None and _moycore.use(self._h):
                _moycore.close()
                _give_arrays(self)
            self._h = 0
            _p8_give(self)
            _sheet_drop(getattr(self, "_sheet_hook", None))
            self._sheet_hook = None
            _put_floor(self._floor)
            self._floor = None
            layer_restore_end(self.ws.run.canvas, self)
            # After the runtime's close: the run's end returns whatever of its
            # loans the close left (native/moy_play).
            if self._run:
                _moy_play.end(self._run)
                self._run = 0


# -- the compiled cart (docs/history/wasm_tier_plan_2026-09.md, phase 3) ------------

# The only two AOT refusals that are TAMPER EVIDENCE -- a module whose
# signature bytes are present but do not verify -- and so stay a hard
# refusal to the ordinary error panel. Every other reason an AOT open can
# fail (no file by this console's name, unsigned without the cart's consent
# to `full_access`, a corrupted key) means only that THIS console's copy of the module is
# unusable, not that the cart is; WasmRun retries those on the interpreter
# instead ("A cart survives its firmware", 2026-09-30).
_AOT_TAMPER_EVIDENCE = ("refused: bad signature", "refused: malformed signature")

# The one non-tamper refusal that names a SIGNED-vs-not cause rather than a
# stale/foreign module: `self.interp_cause` reads this to pick the notice's
# sub-line (`slow.unsigned` against `slow.missing`, runtime/run/player_fit.py).
_AOT_UNSIGNED = "refused: unsigned module"

# A load that stops on a helper the module calls and this firmware's runtime
# does not register ("load: AOT module load failed: resolve symbol <name>
# failed", #229) is the CONSOLE's gap, not the cart's: the module is the one
# this console's chip and format name, and a firmware that registers the
# helper loads it. `self.interp_cause` reads it as "firmware".
_AOT_UNRESOLVED = "resolve symbol "

# A module refused for an import its table does not hold at the module's type
# ("imports <module>.<name>, which is not in the import table at that type",
# libmoy's moy_wasm_check). The interpreter links main.wasm against the same
# table, so it is never retried there: on a T-Deck that retry ran out of
# memory with nothing to gain. The Player shows the cart's update notice.
_AOT_IMPORT_TYPE = "at that type"


def aot_path(cart_dir, main, chip, format):
    """Where a cart's compiled module for `chip` and a compiled-code format
    version sits: its `main` with `.wasm` replaced by `.<chip>.f<format>.aot`,
    in the cart's folder. `format` is normally `_moy_wasm.FORMAT`, this
    console's own. A cart may carry any number of these (one per chip and
    format it has been built for, native/moy_wasm/README.md, "A cart
    survives its firmware") -- this names only the one THIS console would
    take; a name that does not exist is not this console's, and the cart
    plays on the interpreter instead of refusing. How a board finds the
    module is host policy (the plan); tools/wasm_cart.py's `aot_name` states
    the same rule and tests/test_wasm_cart.py holds the two equal."""
    stem = main[:-5] if main.endswith(".wasm") else main
    return "%s/%s.%s.f%s.aot" % (cart_dir, stem, chip, format)


def wasm_head(path):
    """The canonical module's bytes up to the end of its memory section --
    what moy_wasm_check reads the declared memory from. Sections run in id
    order and memory (5) precedes code and data, so this is the module's
    small head, never its body. Everything read, when the file ends first."""
    with open(path, "rb") as f:
        data = f.read(8)
        if data[:4] != b"\0asm":
            return data
        while True:
            sid = f.read(1)
            if not sid:
                return data
            data += sid
            n = shift = 0
            while True:
                b = f.read(1)
                if not b:
                    return data
                data += b
                n |= (b[0] & 0x7F) << shift
                shift += 7
                if not b[0] & 0x80:
                    break
            if sid[0] > 5:
                return data
            body = f.read(n)
            data += body
            if sid[0] == 5 or len(body) < n:
                return data



def _uleb(b, i):
    """The unsigned LEB128 at `b[i]`, and the index past it."""
    v = shift = 0
    while True:
        c = b[i]
        i += 1
        v |= (c & 0x7F) << shift
        shift += 7
        if not c & 0x80:
            return v, i


def _limits(b, i):
    """Past a table's or a memory's limits at `b[i]`."""
    flags = b[i]
    _, i = _uleb(b, i + 1)
    if flags & 1:
        _, i = _uleb(b, i)
    return i


# A value type's letter in a WAMR signature: an import's type as the module
# declares it, beside the table's row (whose `*`, `~` and `$` are one i32).
_VALTYPE = {0x7F: "i", 0x7E: "I", 0x7D: "f", 0x7C: "F"}


def _wamr_type(sig):
    """A WAMR signature as a module types it: `*`, `~` and `$` are i32."""
    return sig.replace("*", "i").replace("~", "i").replace("$", "i")


def _letters(valtypes):
    return "".join(_VALTYPE.get(v, "?") for v in valtypes)


def missing_imports(head, table):
    """What a compiled cart's module imports from "moy" that `table` -- this
    console's import table, each name's WAMR signature by its name
    (`moycore.wasm_table()` on a board and in the browser,
    `wasm_binding.table()` on the host) -- cannot link: `(absent, retyped)`,
    the names the table lacks and the names it has at another type, each in
    the order the module declares them, each once. Every tier's runtime
    answers the Player's `missing(cart)` through this, and the Player refuses
    a cart that names any before it loads: an absent name is a cart built
    for a newer console's table (moy-spec SPEC.md 16.3), a retyped one a cart
    built against an older type of a verb (SPEC.md 16.3: `touch` at level
    1), which needs its update. `head` is the module through its import
    section at least (`wasm_head`). An import from another module or of
    another kind is the cart's own error, which the engine's load check
    names; bytes that do not parse answer what was read before them."""
    absent, retyped = [], []
    if len(head) < 8 or head[:4] != b"\0asm":
        return absent, retyped
    types = []
    i = 8
    try:
        while i < len(head):
            sid = head[i]
            size, i = _uleb(head, i + 1)
            if sid == 1:
                count, j = _uleb(head, i)
                for _ in range(count):
                    n, j = _uleb(head, j + 1)          # past the 0x60 form
                    params = head[j:j + n]
                    n, j = _uleb(head, j + n)
                    results = head[j:j + n]
                    j += n
                    types.append("(%s)%s" % (_letters(params), _letters(results)))
            if sid != 2:
                if sid > 2:
                    break
                i += size
                continue
            count, i = _uleb(head, i)
            for _ in range(count):
                n, i = _uleb(head, i)
                module = head[i:i + n]
                n, i = _uleb(head, i + n)
                name = head[i:i + n]
                i += n
                kind = head[i]
                i += 1
                index = None
                if kind == 0:
                    index, i = _uleb(head, i)
                elif kind == 1:
                    i = _limits(head, i + 1)
                elif kind == 2:
                    i = _limits(head, i)
                elif kind == 3:
                    i += 2
                else:
                    break
                if kind != 0 or module != b"moy":
                    continue
                name = name.decode("utf-8")
                if name in absent or name in retyped:
                    continue
                if name not in table:
                    absent.append(name)
                elif (table[name] is not None and index < len(types)
                      and types[index] != _wamr_type(table[name])):
                    retyped.append(name)
            break
    except (IndexError, ValueError):
        pass
    return absent, retyped


# The sections that follow the export section (7) in a module's order:
# start, element, data count, code and data.
_PAST_EXPORTS = (8, 9, 10, 11, 12)


def wasm_exports(path):
    """The names the module at `path` exports, read from its export
    section and nothing after it (the code is never read). [] for a file
    that is no module or does not parse."""
    out = []
    with open(path, "rb") as f:
        if f.read(8)[:4] != b"\0asm":
            return out
        try:
            while True:
                sid = f.read(1)
                if not sid or sid[0] in _PAST_EXPORTS:
                    return out
                n = shift = 0
                while True:
                    b = f.read(1)
                    if not b:
                        return out
                    n |= (b[0] & 0x7F) << shift
                    shift += 7
                    if not b[0] & 0x80:
                        break
                if sid[0] != 7:
                    f.seek(n, 1)
                    continue
                body = f.read(n)
                count, i = _uleb(body, 0)
                for _ in range(count):
                    k, i = _uleb(body, i)
                    out.append(body[i:i + k].decode("utf-8"))
                    _, i = _uleb(body, i + k + 1)
                return out
        except (IndexError, ValueError):
            return out


def wasm_wants_layout(cart, gate=None):
    """True when the compiled cart's main.wasm exports `_layout` -- a
    compiled or WASI app's responsive opt-in, Python's
    `system_api.wants_layout` for its tier, answered before the canvas is
    chosen. `gate` runs the read under the board's bus gate."""
    path = cart.get("path")
    if not path:
        return False
    p = path + "/" + cart.get("main", "main.wasm")
    try:
        names = gate(lambda: wasm_exports(p)) if gate is not None else wasm_exports(p)
    except OSError:
        return False
    return "_layout" in names


def _sha256_file(path):
    """The hex SHA-256 of the file at `path`, read through one buffer: a
    module's main.wasm (Doom's is 450 KB) never passes through the heap."""
    import hashlib
    h = hashlib.sha256()
    buf = bytearray(4096)
    mv = memoryview(buf)
    with open(path, "rb") as f:
        while True:
            n = f.readinto(buf)
            if not n:
                break
            h.update(buf if n == len(buf) else mv[:n])
    import binascii
    return binascii.hexlify(h.digest()).decode()


class CartFrame:
    """A compiled cart's frame on its way to the glass straight from the
    cart's memory (libmoy's frame hand-off): moy_fold.h's frame fold on the
    banded S3 boards, the PPA's scale on the P4s (p4_canvas.present_frame).

    While a run holds one, every blit the board takes leaves its frame where
    the cart made it and the game canvas is not written: the console's
    composite point hands the frame to the system canvas (`present_frame`),
    which shows it from there and snapshots it by DMA into this run's
    scratch -- the copy shown again when the cart does not replace the frame.
    Anything that must draw over the frame first `settle`s it into the
    canvas, the same bytes the blit would have written; the binding does the
    same itself before the cart's next hook. The scratch is taken before
    the run starts and freed when the run closes, once nothing still reads
    it."""

    # What moy_fold copies of the game canvas over a frame: MOY_FOLD_MAX_PATCHES
    # rects, MOY_FOLD_PATCH_BYTES of them (native/moy_flush/moy_fold.h).
    MAX_PATCHES = 4
    PATCH_BYTES = 8192

    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.lut = array("H", bytearray(512))    # a palette frame's colours
        self.rects = array("h", bytearray(2 * 4 * self.MAX_PATCHES))
        # rect_views[n]: the first n rects, as the fold takes them -- made once
        # rather than sliced on every frame an overlay patches.
        self.rect_views = [None] + [memoryview(self.rects)[:4 * n]
                                    for n in range(1, self.MAX_PATCHES + 1)]
        self.nrects = 0
        self.kept_off = 0                # where the last frame shown sits in the scratch
        self.fmt = 0                     # its layout: moy_fold's LE565 1 / IDX8 2
        self._scratch = None
        self._scratch_b = None           # the glass row the scratch is
        self._kv = None                  # kept_view's slice, and what it was cut for
        self._kv_s = None
        self._kv_off = -1
        self._kv_n = -1

    def take(self):
        """The frame to show, or None: the owed one, as a view into the
        cart's memory (w*h bytes are indices whose colours are now in `lut`,
        2*w*h bytes little-endian RGB565) -- or, on a frame the cart did not
        replace it, the last one shown, still in the scratch while the canvas
        lacks it."""
        view = _moycore.frame(self.lut)
        if view is not None:
            self.fmt = 2 if len(view) == self.w * self.h else 1
            return view
        s = self._scratch
        if s is None or not self.fmt or not _moycore.frame_kept():
            return None
        return self.kept_view(s, self.kept_off,
                              self.w * self.h * (1 if self.fmt == 2 else 2))

    def kept_view(self, s, off, n):
        """`s[off:off + n]`, the frame's copy in the scratch, sliced once for
        as long as the copy lands in the same place."""
        if s is not self._kv_s or off != self._kv_off or n != self._kv_n:
            self._kv = memoryview(s)[off:off + n]
            self._kv_s = s
            self._kv_off = off
            self._kv_n = n
        return self._kv

    def settle(self, canvas=None):
        """Write the frame the game canvas lacks into it: the owed one, or
        the last one shown from its copy. Given the canvas, the opaque rects
        already painted over the frame keep their pixels."""
        n = self.nrects
        self.nrects = 0
        if not n or canvas is None:
            self._write()
            return
        buf = canvas._buf
        stride = getattr(canvas, "_stride", canvas.w)
        r = self.rects
        kept = []
        for i in range(n):
            x = max(0, r[4 * i])
            y = max(0, r[4 * i + 1])
            x1 = min(canvas.w, r[4 * i] + r[4 * i + 2])
            y1 = min(canvas.h, r[4 * i + 1] + r[4 * i + 3])
            for row in range(y, y1):
                a = 2 * (row * stride + x)
                b = a + 2 * (x1 - x)
                if b > a:
                    kept.append((a, bytes(buf[a:b])))
        self._write()
        for a, px in kept:
            buf[a:a + len(px)] = px

    def _write(self):
        """The frame the game canvas lacks written into it."""
        _moycore.frame_settle()

    def patch(self, x, y, w, h):
        """The console is about to paint an opaque rect over the frame on the
        game canvas: the flush shows the canvas there and the frame elsewhere.
        False when the fold holds no more rects -- the painter settles."""
        n = self.nrects
        if n >= self.MAX_PATCHES:
            return False
        r = self.rects
        r[4 * n] = x
        r[4 * n + 1] = y
        r[4 * n + 2] = w
        r[4 * n + 3] = h
        self.nrects = n + 1
        return True

    def presented(self, kept, off):
        """The frame is on its way to the glass; `kept[off:]` is the copy
        the binding writes the canvas from if the cart draws before its next
        blit."""
        self._handed(kept, off)
        self.kept_off = off
        self.nrects = 0

    def _handed(self, kept, off):
        _moycore.frame_presented(kept, off)

    def scratch(self, n):
        """At least `n` bytes of DMA-reachable PSRAM for the frame's
        snapshot, or None when there are none to be had: made before the
        run's load (WasmRun), inside the room the run reserved
        (native/moy_kernel/moy_mem.h, THE RUNS)."""
        s = self._scratch
        if s is not None and len(s) >= n:
            return s
        self._free()
        try:
            b = _glass.buf(n, _glass.ROLE_SCRATCH, 0)
        except MemoryError:
            return None
        if b.origin == _glass.ORIGIN_HEAP:
            b.release()                  # the fold reads it on the feeder: PSRAM or nothing
            return None
        self._scratch_b = b
        s = self._scratch = b.view
        return s

    def close(self, comp):
        """The run is over: wait out whatever still reads the scratch -- an
        in-flight flush's synthesis, the snapshot's copy, an arm no flush has
        taken yet, a PPA op -- put the last frame shown into the canvas, which
        is all that holds the game from here on, and hand the scratch back."""
        if self._scratch is None:
            return
        for name in ("fold_fence", "snap_fence", "frame_fence",
                     "disarm_scale_fold"):
            fn = getattr(comp, name, None)
            if fn is not None:
                fn()
        self._write()
        self._free()

    def drop(self):
        """The run never started: the scratch nothing has read goes."""
        self._free()

    def _free(self):
        b = self._scratch_b
        self._scratch = self._scratch_b = None
        self._kv = self._kv_s = None
        if b is not None:
            b.release()


class SlotFrame(CartFrame):
    """A native game's frame (runtime/run/elf_run.py's ElfGame) on its way
    to the glass from its screen (native/moy_kernel/moy_screen_slot.h) as a
    compiled cart's goes from the cart's memory: its indices through the
    palette frame's colours or the console's, or its little-endian RGB565.
    The screen holds the frame the game presented last until the console's
    next frame call, which runs after the canvas's fence (sync_back), so it
    is the copy a frame not replaced is shown again from; `settle` writes it
    into the game canvas in the wire order (the engine's `wire`). It is made,
    its scratch with it, before the game starts (WasmRun's order), and
    `attach`ed to the game's screen once there is one."""

    def __init__(self, engine, w, h, ws):
        CartFrame.__init__(self, w, h)
        self._e = engine
        self._pid = 0
        self._idx = self._565 = None
        self._ws = ws
        canvas = ws.run.canvas
        self._wire = canvas._wire
        self._swapped = bool(getattr(canvas, "swapped565", False))
        self.owes = False                # the game canvas lacks the screen's frame
        self.off = False                 # held aside: the frames go to the canvas

    def attach(self, pid):
        """Show game `pid`'s screen from here on."""
        px = self._e.screen(pid)
        n = self.w * self.h
        self._pid = pid
        self._idx = px[:n]
        self._565 = px[:2 * n]

    def shown(self):
        """The game's frame call took a new frame."""
        self.owes = True

    def take(self):
        if not self.owes or not self._pid:
            return None
        k = self._e.lut(self._pid, self.lut, self._wire, self._swapped)
        if k < 0:
            return None
        if k == 4:                       # moy_screen_slot.h's DIRECT
            self.fmt = 1
            return self._565
        self.fmt = 2
        return self._idx

    def _write(self):
        if not self.owes or not self._pid:
            return
        self.owes = False
        gc = self._ws.run.canvas
        self._e.wire(self._pid, gc._buf, getattr(gc, "_stride", gc.w), self._wire,
                     self._swapped)

    def _handed(self, kept, off):
        pass


class WasmRun(MoycoreRun):
    """One compiled cart run: moycore's console with libmoy's wasm import
    table on it and the engine (moy_wasm) running the cart's module on its own
    thread. The same shape as MoycoreRun -- the snapshot, the tick, quit, view,
    the audio queue and pmem are that class's -- so only construction is
    written here."""

    def __init__(self, ws, ns, src):
        del src                          # a compiled cart has no source text
        if (_moycore is None or not getattr(_moycore, "WASM", 0)
                or _moy_wasm is None):
            raise RuntimeError("moycore has no wasm engine in this build")
        project = ws.run.project
        cart = getattr(project, "cart", None) or ws.cart or {}
        path = cart["path"]
        main = cart.get("main", "main.wasm")
        pages = cart.get("memory")
        if not pages:
            raise RuntimeError('refused: the manifest declares no "memory"')
        # A module for THIS console (chip + compiled-code format version) is
        # found by name, never opened to find out whether it matches
        # (native/moy_wasm/README.md, "A cart survives its firmware",
        # 2026-09-30): a stale or foreign one is simply the wrong file name,
        # so it is absent to this console, same as no module at all, and the
        # cart plays on the interpreter -- main.wasm itself, which needs
        # neither key nor signature. `self.interp` is what the Player reads
        # to show the short notice (never the blocking panel a missing or
        # unsigned module used to get); `self.interp_cause` ("missing",
        # "unsigned" or "firmware") is which sub-line it shows.
        #
        # An engine with no compiled-module tier -- the browser's
        # (native/moy_wasm_web), whose CHIP is None -- runs main.wasm itself
        # at its full speed: no module is looked for, none is missing, and
        # the cart is never "slow" for it.
        native = _moy_wasm.CHIP is not None
        has_module = False
        module = None
        if native:
            module = aot_path(path, main, _moy_wasm.CHIP, _moy_wasm.FORMAT)
            try:
                open(module, "rb").close()
                has_module = True
            except OSError:
                pass
        # main.wasm is the cart: an AOT module is a compiled form of it. A
        # cart without one is off the shelf already (moy_carts.load), so this
        # is the file gone between the scan and the run, refused by name.
        try:
            head = wasm_head(path + "/" + main)
        except OSError:
            raise RuntimeError("refused: this cart's %s is not on this console" % main)
        sha = _sha256_file(path + "/" + main) if has_module else None
        self.interp = native and not has_module
        self.interp_cause = "missing" if self.interp else None
        self.ws = ws
        self.ns = ns
        self._dt = 0.0
        canvas = ws.run.canvas
        sheet_pix = _sheet_of(project)
        # the run's own map (`ProjectStore.play_world`); a harness's bare
        # project carries only `tilemap`
        tilemap = (getattr(project, "play_map", None) or getattr(project, "tilemap", None)
                   if project is not None else None)
        flags = _run_flags(project)
        self._I_BTN = _moycore.SNAP_BTN
        self._I_BTNP = _moycore.SNAP_BTNP
        self._I_SNAP = snap_slots(_moycore)
        self._aq_ops = audio_ops(_moycore)
        self._touch_out = [0, 0, 0, 0]
        self._masks = [0, 0]
        self._mask_inp = None
        self._mask_ok = False
        self._split_us = array("i", bytearray(8))
        self._split = [0.0, 0.0]
        self._I_QUIT = _moycore.SNAP_QUIT
        self._I_TEXT = _moycore.SNAP_TEXTMODE
        self._I_KEY = _moycore.SNAP_KEY
        self.snap, self.aq, self.pmem_img = _run_arrays()
        pmem = getattr(ws.run.project, "pmem", None)
        cells = getattr(pmem, "cells", None) if pmem is not None else None
        if cells is not None:
            for i in range(min(256, len(cells))):
                self.pmem_img[i] = int(cells[i])
        wire = getattr(canvas, "_wire", None)
        import device_canvas
        if wire is None:
            wire = device_canvas._PAL565_WIRE_BUF
        swapped = device_canvas.PAL565_WIRE is not device_canvas.PAL565
        cfg = cfg_blob(ns.get("_moy_cfg") if hasattr(ns, "get") else None) or None
        self._pins = None
        try:
            self._h = _moycore.run_begin(
                canvas._buf, canvas.w, canvas.h, wire,
                sheet_pix,
                getattr(tilemap, "cells", None),
                getattr(tilemap, "w", 0) or 0, getattr(tilemap, "h", 0) or 0,
                self.snap, self.aq, self.pmem_img, cfg, flags, False, None, None)
        except BaseException:
            _give_arrays(self)
            raise
        self.pmem_saves = _pmem_to(pmem)
        _sheet_file(project, self._h, sheet_pix)
        self._sheet_hook = _sheet_adopt(project, self._h, sheet_pix)
        self.snap[_moycore.SNAP_PLAYERS] = 1
        # The cart's reads and its written files (moy-spec SPEC.md 16.12) are
        # moycore's C over the kernel's volume, inside the board's bus gate
        # (native/moy_store/moy_files.h). The cart's consent, as it stands at
        # this load, decides whether an AOT module with no signature may load
        # (app_perms.run_admits_unsigned, the engine's moy_ota_admit_module);
        # the engine checks everything else either way. The engine raises
        # MemoryError when it cannot hold the module file, and a run left
        # open here would refuse every later cart's run_begin.
        unsigned_ok = run_admits_unsigned(ws, cart)
        writable = cart.get("writable") or ()
        joined = "\0".join(writable) if writable else None
        ring = cart.get("audio_ring") or 0
        # The app's run (the Player's, moy_app's `run()`): its imports from
        # the app extension serve its grant, and its load is checked against it.
        app = ns.get("_moy_app")

        lay = ns.get("_moy_layout") if hasattr(ns, "get") else None
        # Moybyte's extensions the cart declares (native/moycore/
        # moycore_wasm_ext.h), and the scenes and paint images theirs read.
        exts = wasm_exts(cart)

        def _open(target, target_sha, interp):
            return _moycore.wasm_open(target, head, int(pages), target_sha, path,
                                      swapped, unsigned_ok, interp, joined, ring,
                                      app, lay, exts)

        # The frame's scratch is made before the run's load, inside the room
        # the Player reserved for the run (native/moy_kernel/moy_mem.h, THE
        # RUNS).
        sc = getattr(ws, "sys_canvas", None)
        frame = None
        if getattr(sc, "presents_frames", False):
            frame = CartFrame(canvas.w, canvas.h)
            sc.frame_scratch(frame, canvas.w, canvas.h)
        try:
            put_wasm_media(ns, exts, _moycore.image_put, _moycore.scene_put)
            if has_module:
                err = _open(module, sha, False)
                if (err and not err.startswith(_AOT_TAMPER_EVIDENCE)
                        and _AOT_IMPORT_TYPE not in err
                        and not _moycore.wasm_ran()):
                    # Not tamper evidence -- a mismatched or unsigned module,
                    # despite carrying this console's own file name (rare: a
                    # push tool built it unsigned, or the file is corrupt),
                    # or one calling a helper this firmware lacks. The cart
                    # itself is fine; only this console cannot use its
                    # module, so it plays on the interpreter, exactly as it
                    # would have with no module at all. A module that loaded
                    # and ran its _init (`wasm_ran`) is past that: its error
                    # is a trap in the cart's own code, the cart's to show.
                    self.interp = True
                    self.interp_cause = (
                        "unsigned" if err.startswith(_AOT_UNSIGNED)
                        else "firmware" if _AOT_UNRESOLVED in err
                        else "missing")
                    err = _open(path + "/" + main, None, True)
            else:
                err = _open(path + "/" + main, None, True)
        except BaseException:
            _moycore.close()
            _give_arrays(self)
            if frame is not None:
                frame.drop()
            raise
        if err:
            try:
                _moycore.close()
                _give_arrays(self)
                if frame is not None:
                    frame.drop()
            finally:
                raise RuntimeError(err)
        self._view = None
        self._sync_view()
        self.init = None                 # _init ran inside wasm_open, after _layout
        self.layout = self._relayout if lay is not None else None
        self.update = self._update
        self.draw = self._draw_noop
        # Frames go to the glass from the cart's memory where the system
        # canvas can show them that way -- blit565's on every such board,
        # blit's where it can also resolve a palette; everywhere else the
        # blit writes the canvas as it always has.
        self.frame = frame
        self._palette = bool(getattr(sc, "presents_palette_frames", True))
        if frame is not None:
            ws.run.cart_frame = frame
            _moycore.take_frames(True, self._palette)

    def mute(self, on):
        """Held aside, the run's frames go to its canvas, which its window
        shows: its blits stop leaving them in its memory and the one it
        owes is written; given back, they go to the glass from there again.
        The CartFrame travels with the run's world (runtime/shell/procs.py)."""
        MoycoreRun.mute(self, on)
        if self.frame is not None and self._h:
            _moycore.use(self._h)
            if on:
                _moycore.take_frames(False)
                _moycore.frame_settle()
            else:
                _moycore.take_frames(True, self._palette)

    def close(self):
        f = self.frame
        if f is not None:
            self.frame = None
            if self.ws.run.cart_frame is f:
                self.ws.run.cart_frame = None
            f.close(getattr(self.ws, "comp", None))
        MoycoreRun.close(self)


class LuaRuntime:
    """`ws.runtimes["lua"]`: called with `(ns, src)` it starts a
    MoycoreRun; before it does, the Player asks whether the cart opts into
    the responsive surface (`wants_layout`, lua_ext's probe)."""

    wants_layout = staticmethod(wants_layout)

    def __init__(self, ws):
        self.ws = ws

    def __call__(self, ns, src):
        floor = _radio_room(self.ws)
        try:
            run = MoycoreRun(self.ws, ns, src)
        except BaseException:
            _put_floor(floor)
            raise
        run._floor = floor
        return run


def make_moycore_runtime(ws):
    """The Lua runtime factory, or None when unavailable."""
    if _moycore is None:
        return None
    return LuaRuntime(ws)


# The most linear memory a footprint is asked about: 1 GiB, past any board's
# PSRAM, so a larger declaration is simply too big and never overflows the
# engine's machine word.
_MAX_PAGES = 16384


class WasmRuntime:
    """`ws.runtimes["wasm"]`: called with `(ns, src)` it starts a WasmRun,
    and before it does, the Player asks it what the cart imports that this
    console lacks (`missing`), what the cart's load needs (`footprint`) and
    what this board can give (`memory`)."""

    def __init__(self, ws):
        self.ws = ws

    def __call__(self, ns, src):
        cart = getattr(self.ws, "cart", None) or {}
        if cart.get("wasi"):
            from wasi_run import WasiApp
            return WasiApp(self, self.ws, cart, ns.get("_moy_app"), ns.get("_moy_layout"))
        return WasmRun(self.ws, ns, src)

    def footprint(self, cart):
        """(total, block) the cart's load takes from PSRAM, by the engine's
        own sizing (moy_wasm.footprint / interp_footprint): its declared
        memory, the file it loads and the pool that file gets. None when
        there is nothing to measure -- no "memory", no cart path -- and the
        load's own refusal says why.

        The file is this console's own AOT module when the cart carries one;
        when it does not, the cart plays on the interpreter instead
        (native/moy_wasm/README.md, "A cart survives its firmware"), and
        the fit check sizes against main.wasm itself with the INTERPRETED
        rule -- its pool is a different (measured) shape, and its module file
        is never freed back to the linear memory the way an AOT load's is
        (native/moy_wasm/README.md, "The interpreter tier") -- rather than
        skipping a cart with no matching module, or sizing it as AOT would.
        An engine with no compiled-module tier (CHIP None, the browser's)
        sizes main.wasm by its one rule."""
        shape = self._shape(cart)
        return None if shape is None else self.footprint_of(*shape)

    def _shape(self, cart):
        """(pages, module bytes, shape) of the cart's load, as `footprint`
        reads them, or None with nothing to measure: the shape is True for
        the interpreter, False for an AOT module relocated into PSRAM, or the
        engine's own (moy_wasm.shape: SHAPE_XIP, SHAPE_IN_PLACE)."""
        pages = cart.get("memory")
        path = cart.get("path")
        if not pages or not path:
            return None
        main = cart.get("main", "main.wasm")
        import os
        gate = getattr(self.ws, "with_sd", None)

        def _size(p):
            return gate(lambda: os.stat(p)[6]) if gate is not None else os.stat(p)[6]

        size = None
        interp = True
        if _moy_wasm.CHIP is not None:
            try:
                module = aot_path(path, main, _moy_wasm.CHIP, _moy_wasm.FORMAT)
                size = _size(module)
                interp = False
                # an XIP module's load holds no text, and none of its file
                # where the code area holds it (moy_wasm_footprint.h's shapes)
                shape = getattr(_moy_wasm, "shape", None)
                if shape is not None:
                    interp = gate(lambda: shape(module)) if gate is not None else shape(module)
            except OSError:
                pass
        if size is None:
            try:
                size = _size(path + "/" + main)
            except OSError:
                return None
        if not size:
            return None
        return pages, size, interp

    def missing(self, cart):
        """`(absent, retyped)`: the names the cart's main.wasm imports that
        this console's table lacks, and those it has at another type
        (`missing_imports`), which the Player refuses it for before it loads.
        Both empty when there is nothing to read -- no module, or an engine
        that does not report its table -- and the load answers for itself."""
        table = getattr(_moycore, "wasm_table", None)
        path = cart.get("path")
        if table is None or not path:
            return [], []
        p = path + "/" + cart.get("main", "main.wasm")
        gate = getattr(self.ws, "with_sd", None)
        try:
            head = gate(lambda: wasm_head(p)) if gate is not None else wasm_head(p)
        except OSError:
            return [], []
        return missing_imports(head, table())

    def wants_layout(self, cart):
        """Whether the cart's module exports `_layout` (`wasm_wants_layout`)."""
        return wasm_wants_layout(cart, getattr(self.ws, "with_sd", None))

    def footprint_of(self, pages, module_len, interp):
        """`footprint` from the numbers alone: `pages` of declared memory and
        a module file of `module_len` bytes, interpreted or not. What Get
        Carts asks before a download, off the index (#124)."""
        memory = min(int(pages), _MAX_PAGES) * 65536
        if interp is True or interp == 1:
            return _moy_wasm.interp_footprint(memory, int(module_len))
        if interp:
            return _moy_wasm.footprint(memory, int(module_len), int(interp))
        return _moy_wasm.footprint(memory, int(module_len))

    def memory(self, cart=None):
        """(free, largest block) of the memory a cart loads into, the
        engine's own report: PSRAM on a board, the largest memory the
        browser gives one module there. With `cart`, the free its load can
        count on (`memory_of`)."""
        shape = None if cart is None else self._shape(cart)
        if shape is not None:
            return self.memory_of(*shape)
        m = _moy_wasm.mem()
        return m[3], m[4]

    def install_shape(self):
        """The shape a module installed now loads in, asked before its
        download (Get Carts): in place from the code area where sessions run
        modules from it (moy_wasm.area), which the install writes it into,
        else False, relocated into PSRAM. A guess the module itself may
        overrule (an `xip 0` build, an unsigned one): the Player's check at
        launch reads its file and answers for that."""
        area = getattr(_moy_wasm, "area", None)
        return _moy_wasm.SHAPE_IN_PLACE if area is not None and area()[0] else False

    def memory_of(self, pages, module_len, interp):
        """`memory` for a load of `footprint_of`'s numbers: the engine's
        answer (moy_wasm.usable), the free PSRAM as the kernel's VM-stop
        verdict counts it -- on a board whose big blocks are pages, what the
        heap's pieces give as whole pages -- and the largest block."""
        memory = min(int(pages), _MAX_PAGES) * 65536
        return _moy_wasm.usable(memory, int(module_len), int(interp))

    RUNNING = -100                       # moy_wasi.h's MOY_WASI_RUNNING

    def command(self, cart, argv, roots=(), bg_pid=0, budget_ms=0, run=None):
        """A WASI command cart run as `argv` in the shell session the door's
        crossing runs in (runtime/shell/sh_door.py, native/moy_wasm/moy_wasi.h),
        its app rows answered for `run` (compiled_run's), to its end, the
        task's watchdog fed while it runs: (exit status, None), or -1 (a
        trap) or -3 (it did not run) and the reason."""
        got = self._start(cart, argv, roots, bg_pid, budget_ms, run)
        if got[1] is not None:
            return got
        got = (self.RUNNING, None)
        while got[0] == self.RUNNING:
            got = _moy_wasm.command_step(1000)
        return got

    def start(self, cart, argv, roots=(), pid=0, budget_ms=0, run=None):
        """`command`'s run started in the foreground and left running, as the
        shell door's job (moy_wasi.h's "IN STEPS"): (0, None), or (-3, why).
        `step` serves it and `cancel` ends it; one runs at a time."""
        del pid
        return self._start(cart, argv, roots, 0, budget_ms, run)

    def step(self, pid, max_ms):
        """The run's calls served for `max_ms` at most: (RUNNING, None), or
        `command`'s answer once it has ended."""
        del pid
        return _moy_wasm.command_step(max_ms)

    def cancel(self, pid):
        """The run ended as Ctrl-C ends it: (130, None) unless it had exited."""
        del pid
        return _moy_wasm.command_stop()

    def _start(self, cart, argv, roots, bg_pid, budget_ms, run):
        """The run started: (0, None), or (-3, why)."""
        start = getattr(_moy_wasm, "command_start", None)
        if start is None:
            return -3, "this firmware runs no commands"
        joined = "".join(r + "\0" for r in roots) or None
        argv = tuple(argv)
        return self._launch(cart, lambda path, sha, interp, unsigned_ok: start(
            path, sha, interp, unsigned_ok, argv, joined, bg_pid, budget_ms, run))

    def _launch(self, cart, start):
        """`start(path, want_sha, interp, allow_unsigned)` on the cart's
        module for this console where it carries one, as a cart's is, and
        on main.wasm on the interpreter where it carries none or that one is
        refused for anything but tamper evidence. start's answer, (code,
        why) with -3 for a refusal."""
        path = cart["path"]
        main = cart.get("main", "main.wasm")
        unsigned_ok = run_admits_unsigned(self.ws, cart)
        if _moy_wasm.CHIP is not None:
            module = aot_path(path, main, _moy_wasm.CHIP, _moy_wasm.FORMAT)
            try:
                open(module, "rb").close()
            except OSError:
                module = None
            if module is not None:
                sha = _sha256_file(path + "/" + main)
                code, err = start(module, sha, False, unsigned_ok)
                if code != -3 or err.startswith(_AOT_TAMPER_EVIDENCE):
                    return code, err
        return start(path + "/" + main, None, True, unsigned_ok)

    def service(self, cart, pid, run=None):
        """The cart started as service `pid` (native/moy_wasm/moy_wasi.h, A
        SERVICE): its `_start` on a task of its own, its argv the cart's id;
        its module chosen as `command`'s is, its app rows answered for
        `run`, the app grant compiled_run made. None, or why it did not
        start: an engine with no services (the browser's, whose page has
        one thread: native/moy_wasm_web/README.md) refuses it."""
        if not hasattr(_moy_wasm, "service_start"):
            return "a wasm service does not run on this console"
        app_id = cart.get("id") or ""

        def start(path, sha, interp, unsigned_ok):
            why = _moy_wasm.service_start(path, sha, interp, unsigned_ok, pid, app_id, run)
            return (0, None) if why is None else (-3, why)
        return self._launch(cart, start)[1]

    def stop(self, pid):
        """Service `pid` stopped: its descriptor hung up, killed (137) past
        its time. Its exit status, or -1 for no such service."""
        return _moy_wasm.service_stop(pid)

    def reap(self):
        """[(pid, exit status)] of the services that ended: by themselves, a
        trap (134), or killed by the watchdog (137)."""
        return _moy_wasm.service_reap()

    def figures(self, pid):
        """(linear memory bytes, its wakes' cost in us) of live service
        `pid`, or None once it has ended."""
        return _moy_wasm.service_info(pid)

    def keep(self, pid):
        """Service `pid` made a Player app's run (runtime/run/wasi_run.py):
        the reap leaves its end to its stop. Whether there is one."""
        return _moy_wasm.service_keep(pid)

    def done(self, pid):
        """Whether service `pid`'s `_start` has returned."""
        return _moy_wasm.service_done(pid)


def make_wasm_runtime(ws):
    """The compiled-cart runtime, or None when this build has no engine
    (moycore's WASM flag is the build's own answer)."""
    if (_moycore is None or not getattr(_moycore, "WASM", 0)
            or _moy_wasm is None):
        return None
    return WasmRuntime(ws)


def make_runtimes(ws):
    """`ws.runtimes` for this build: every runtime the image carries, by the
    manifest name a cart gives it. An absent key is a runtime this build lacks,
    and the Player's runtime-missing panel is what a cart naming it gets."""
    out = {}
    from elf_run import make_elf_runtime
    for name, make in (("lua", make_moycore_runtime), ("wasm", make_wasm_runtime),
                       ("elf", make_elf_runtime)):
        rt = make(ws)
        if rt is not None:
            out[name] = rt
    return out
