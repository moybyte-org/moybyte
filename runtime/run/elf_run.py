# Map (grep -n a name to jump there):
#   is_cart                           a compiled cart whose C builds for both targets
#   scene_rows                        a scene's actor records and flags texts, as moybyte.scenes answers
#   game_data                         what a compiled cart's native module reads at its start
#   _sections                         a module's section headers, read with nothing of its code
#   elf_defines                       whether a module defines a dynamic symbol
#   elf_rows                          the OS table rows a module calls
#   channels                          which of a game's channels a run opens
#   read_buttons                      the frame's held and pressed button masks
#   key_ring                          the typed keys a run has not yet been sent
#   fill_words                        an app's input words for this frame
#   RunInput                          the buttons and input words a run's frame message carries
#   stop_text                         a run's end code and fault as a sentence
#   ElfRuntime                        ws.runtimes["elf"]: commands, services and games
#   make_elf_runtime                  the native tier, or None when the image carries none
#   ElfGame                           a native game or app run in steps, frame by frame
#   ElfGame._release                  the process a run with no player began, ended
"""`ws.runtimes["elf"]`: the native tier (native/moy_elf/README.md) on every
tier, over the engine that tier carries -- `moy_elf` on a board, the host's
`elf_binding` (runtime/host/elf_binding.py) in the simulator. Both answer the
same calls: CHIP, the chip a module must be built for;
command(path, argv, roots, pid, id, bg_pid, budget_ms) -> (status, why), the
whole run; and the same run in steps (native/moy_elf/moy_os.h), which the
shell's door takes for a foreground command so the console goes on while it
runs: start(path, argv, roots, pid, id, budget_ms) -> (0 or REFUSED, why),
step(pid, max_ms) -> RUNNING or the exit status, cancel(pid) -> 130. The
runtime answers the door's job contract, the WASI runtime's too: start ->
(0, None) or (REFUSED, why), step and cancel -> (code, why). A service is
the scheduler's (runtime/system/sched_compiled.py, COMPILED SERVICES):
service(cart, pid, run) -> None or why, stop(pid), reap() and figures(pid).

A GAME is the cart played in the Player (any type but a command or a
service, which the Terminal and the scheduler run): called with `(ns, src)`
the runtime starts the cart's module as the run's process (moy_os.h, A GAME)
and answers an ElfGame, the shape every runtime's run has
(`init`/`update`/`draw`/`close`). Each tick posts the frame message with the
buttons and waits up to the tick's time for a present; the draw puts the
presented screen into the run's canvas through the one canvas class's
`blit_indices`, or, for a run set `from_slot`, leaves it in the screen's slot,
where `kept` hands the last frame taken until the next tick (a wallpaper's,
which the desk scales from there: wallpaper._Hosted). An APP (its manifest's type "app") draws with the toolkit
it links (sdk/include/moybyte/ui.h): its screen is RGB565, drawn with
`blit565`, and its frame message carries the input words the toolkit reads
(moy_os.h's MOY_OS_FRAME_IN_*: the pointer, the key typed, the ui face and
the canvas's byte order); a key typed while the app has not read the last
message waits for the next one (key_ring). A game whose main returns 0 quits; any other end is a stop
the stop card reports, a signal by its name and, where the console keeps
one (a P4's isolation), its fault record. The Player asks `footprint` and
`memory` first, as it asks a compiled cart's runtime.

A command granted the "network" permission runs with the socket rows
(`net=True`, the engine's NET flag), and its first socket holds the radio
for it under the lease tag "native" (`NET_TAG`) until its end: the engine
calls `_net(pid, hold)` on the task that serves the session, and the radio
is let go when no native process holds it.

A native cart carries one module a chip, `main.<chip>.elf` beside its
manifest (tools/elf_cart.py), and its manifest's `"moybyte": {"native":
[chips]}` names them; a cart with none for this console does not run here.
A compiled cart (`"runtime": "wasm"`) naming chips carries both modules
(sdk/README.md, "A compiled cart"), and `app_perms.tier_of` says which the
console runs. A game is handed `game_data` at its start and has a stream,
its pmem and its files where its module calls their rows (`channels`), and
hears the pointer and the key typed in its frame words. A compiled cart's
frames, and those of a module that presents colours, are of any kind: its indices in the console's palette, a palette frame
(its indices and their colours) or RGB565, the colours little-endian
(native/moy_kernel/moy_screen_slot.h). Where the system canvas shows a
compiled cart's frames from the cart's memory (`presents_frames`), a game's
go to the glass from its screen the same way (moycore_glue's SlotFrame,
the run's `cart_frame`), and everywhere else the draw writes them into the
canvas in its wire order (the engine's `wire`). A game's run is the
kernel Player's too (`play_begin`): full screen, the kernel's front takes
its frames (native/moy_play/moy_play.h, THE NATIVE GAME IN FRONT) and no
console Python runs a frame.
An app's service entry `<stem>.elf` (scheduler.as_service) is a module
`<stem>.<chip>.elf` a chip, the chips those the folder carries.
A module that carries a signature must verify; one with none runs only when
its consent admits it (`app_perms.run_admits_unsigned`, the engine's UNSIGNED
flag), the one rule the compiled tier's AOT modules follow too.
"""

REFUSED = -3
RUNNING = -100          # moy_os.h's MOY_OS_RUNNING
ENDED = -4              # moy_os.h's MOY_OS_ENDED
FRAME_SENT, FRAME_SHOWN, FRAME_DIRECT, FRAME_PALETTE = 1, 2, 4, 8
MIXED = 3               # moy_screen_slot.h's MOY_SCREEN_SLOT_MIXED: a compiled cart's screen
# moy_os.h's MOY_OS_SOUND_*, in moycore_run.h's AQ_* order (lua_ext.drain_audio's
# ops), MOY_OS_SOUND_MAX and MOY_OS_SOUND_ROW.
SOUND_OPS = (0, 1, 2, 3, 4, 5)
SOUND_MAX = 32
SOUND_ROW = 5
NET_TAG = "native"
MIB = 1024 * 1024
SPARE = 21              # moy_mem.stats()' spare_bytes (moy_mem.h's moy_mem_stats_t)
STACK = 16 * 1024       # moy_os_default_caps' stack: a game's one thread
# The longest a tick waits for a present, so a game that falls behind costs
# the console a frame at its slowest.
WAIT_US_MAX = 50000
# A signal's name, its exit status 128 + the number (moy_os.h, the faults).
SIGNALS = {4: "SIGILL", 5: "SIGTRAP", 7: "SIGBUS", 9: "SIGKILL", 11: "SIGSEGV",
           31: "SIGSYS"}
WHAT = {4: "an illegal instruction", 5: "a breakpoint", 7: "a misaligned access",
        9: "killed", 11: "a memory fault", 31: "a call the console lacks"}

from lua_ext import NO_START, cfg_blob, drain_audio, put_scenes, run_face, run_room, wasm_exts
from moy_input import pointer_state, P_LIVE, P_HELD, P_CLICK
from moy_store_base import run_writable
from players import start_players
import moy_play as _moy_play
import moybyte as _moybyte
from ticks import _ticks_us, _ticks_diff, whole_ms
import moy_evq as _evq
import moy_mem as _mem

from array import array

# moy_os.h's MOY_OS_FRAME_IN_*: an app's input words.
IN_X, IN_Y, IN_PTR, IN_KEY, IN_FACE, IN_SWAP = range(6)
IN_ROOM_X, IN_ROOM_Y, IN_ROOM_W, IN_ROOM_H = range(6, 10)
IN_LAYOUT_W, IN_LAYOUT_H, IN_LAYOUT_FS = range(10, 13)
IN_REP, IN_KEYREP = range(13, 15)
IN_WORDS = 16
# ...and a game's seats after them (moy_os.h's MOY_OS_FRAME_IN_PLAYERS on;
# sdk/include/moybyte/frame.h, THE SEATS): its players, a match frame's
# seed, and players 1 to PLAYERS_MAX - 1's buttons held and pressed.
IN_PLAYERS, IN_SEED = 16, 17
PLAYERS_MAX = 4
WORDS = 18 + 2 * (PLAYERS_MAX - 1)


# The data a compiled cart's native module reads at its start (moy_game_data;
# its layout is sdk/src/moycart.c's): an entry's kind.
D_SHEET, D_FLAGS, D_MAP, D_CFG, D_PMEM, D_SCENE, D_IMAGE, D_WIRE, D_SEATS = range(1, 10)
ACTOR_TAG = 16          # moycore_lua.h's MOYCORE_ACTOR_TAG


def is_cart(cart):
    """Whether `cart` is a compiled cart's native module (a `"runtime": "wasm"`
    cart with a module a chip, sdk/include/moybyte/cart.h): its game reads
    `game_data` and hears the pointer and keys in its frame words."""
    return bool(cart) and bool(cart.get("native")) and cart.get("runtime") == "wasm"


def _i32(v):
    """A scene field as moycore_lua.c's row_record reads it: a number made an
    int (truncated), anything else 0."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return 0
    try:
        return max(-0x80000000, min(0x7FFFFFFF, int(v)))
    except (OverflowError, ValueError):
        return 0


def _tag(v):
    """An actor's tag as row_record spells it, cut at ACTOR_TAG - 1 bytes."""
    if v is True:
        t = "True"
    elif v is False:
        t = "False"
    elif v is None:
        t = "None"
    else:
        t = v if isinstance(v, str) else str(v)
    b = t.encode()[:ACTOR_TAG - 1]
    return b + bytes(ACTOR_TAG - len(b))


def scene_rows(text):
    """A scene's JSON text as moybyte.scenes answers it (moycore_wasm_ext.h):
    its actors' records and their "flags" objects as JSON texts."""
    import json
    import struct
    try:
        rows = json.loads(text)
    except ValueError:
        rows = None
    recs, flags = bytearray(), []
    for r in rows if isinstance(rows, list) else ():
        if not isinstance(r, dict):
            continue
        recs += struct.pack("<iiii", _i32(r.get("tile")), _i32(r.get("x")), _i32(r.get("y")),
                            _i32(r.get("flip")))
        recs += _tag(r.get("tag", ""))
        f = r.get("flags")
        flags.append(json.dumps(f).encode() if isinstance(f, dict) else b"")
    out = bytearray(struct.pack("<I", len(flags))) + recs
    for f in flags:
        out += struct.pack("<I", len(f)) + f
    return out


def game_data(ws, cart, ns):
    """What a compiled cart's native module reads at its start (moy_game_data,
    sdk/src/moycart.c): the run's sprites, flags, map, config and pmem, the
    scenes and paint images of the extensions its manifest declares, as the
    console hands a wasm run of the same cart (device/moycore_glue.py's
    WasmRun, on every tier), the canvas's words for the
    palette, which a direct-colour frame's drawn pixels become, and the
    players the run starts with, which `players()` answers in its `_init`,
    before its first frame message brings the seats."""
    import struct
    project = getattr(getattr(ws, "run", None), "project", None)
    parts = []

    def put(kind, name, data):
        nb = name.encode()[:255]
        parts.append(struct.pack("<BB", kind, len(nb)) + nb + struct.pack("<I", len(data)))
        parts.append(data)

    sheet = getattr(project, "sheet", None)
    pix = getattr(sheet, "pix", sheet)
    if pix is not None:
        put(D_SHEET, "", pix)
    flags = getattr(project, "flags", None)
    if flags is not None:
        put(D_FLAGS, "", bytes(flags))
    tm = getattr(project, "play_map", None) or getattr(project, "tilemap", None)
    cells = getattr(tm, "cells", None)
    if cells is not None:
        put(D_MAP, "", struct.pack("<HH", int(tm.w), int(tm.h)) + bytes(cells))
    cfg = cfg_blob(ns.get("_moy_cfg"))
    if cfg:
        put(D_CFG, "", cfg)
    pm = getattr(getattr(project, "pmem", None), "cells", None)
    if pm is not None:
        put(D_PMEM, "", bytes(pm))         # 256 int32, as the record keeps them
    exts = wasm_exts(cart)
    if exts & 1:
        put_scenes(ns, lambda name, text: put(D_SCENE, name, scene_rows(text)))
    if exts & 2:
        from moyimg import decode_moyimg
        imgs = ns.get("_moy_images") or {}
        for name in imgs:
            blob = imgs[name]
            got = decode_moyimg(blob) if isinstance(blob, (str, bytes, tuple)) else None
            if got is not None:
                put(D_IMAGE, name, struct.pack("<HH", got[0], got[1]) + bytes(got[2]))
    wire = getattr(getattr(getattr(ws, "run", None), "canvas", None), "_wire", None)
    if wire is not None and len(wire) >= 64:
        put(D_WIRE, "", struct.pack("<64H", *[int(wire[i]) for i in range(64)]))
    put(D_SEATS, "", struct.pack("<I", min(start_players(ws), PLAYERS_MAX)))
    total = 12 + sum(len(p) for p in parts)
    parts.insert(0, b"MOYG" + struct.pack("<II", total, len(parts) // 2))
    # Off the gc heap: the sheet alone is 32 KB, and the heap may not grow
    # while the start holds its room (Player._start_runtime).
    out, at = _mem.buf(total), 0
    view = memoryview(out)
    for p in parts:
        view[at:at + len(p)] = memoryview(p)
        at += len(p)
    return out


def _sections(f):
    """The open module `f`'s section headers, each (name, type, offset, size,
    link, entry size), its name an offset into the names' section, and that
    section's index; ([], 0) for no ELF."""
    import struct
    ident = f.read(64)
    if ident[:4] != b"\x7fELF" or ident[5] != 1:
        return [], 0
    wide = ident[4] == 2
    shoff, = struct.unpack_from("<Q" if wide else "<I", ident, 40 if wide else 32)
    each, n, names = struct.unpack_from("<HHH", ident, 58 if wide else 46)
    f.seek(shoff)
    b = f.read(each * n)
    out = []
    for o in range(0, each * n, each):
        if wide:
            nm, t, _fl, _ad, off, size, link, _in, _al, es = struct.unpack_from("<IIQQQQIIQQ", b, o)
        else:
            nm, t, _fl, _ad, off, size, link, _in, _al, es = struct.unpack_from("<10I", b, o)
        out.append((nm, t, off, size, link, es))
    return out, names


def elf_defines(path, name):
    """True when the module at `path` (an ELF shared object, signed or not:
    a signature trails the module) defines dynamic symbol `name` -- what a
    native app exports, as the SDK's `moybyte/ui.h` exports its `_layout`.
    Reads the section headers, the dynamic symbol table and its strings,
    nothing of the code."""
    import struct
    want = name.encode()
    with open(path, "rb") as f:
        sects, _names = _sections(f)
        for _nm, t, off, size, link, es in sects:
            if t != 11 or link >= len(sects):        # SHT_DYNSYM
                continue
            soff, ssize = sects[link][2:4]
            f.seek(soff)
            strs = f.read(ssize)
            f.seek(off)
            syms = f.read(size)
            wide = es == 24                          # Elf64_Sym, else Elf32_Sym
            es = es or 16
            for k in range(es, size - es + 1, es):
                nm, = struct.unpack_from("<I", syms, k)
                shndx, = struct.unpack_from("<H", syms, k + (6 if wide else 14))
                if shndx and strs[nm:nm + len(want) + 1] == want + b"\0":
                    return True
            return False
    return False


def elf_rows(path):
    """The OS table's rows the module at `path` calls, which its section
    .moy.rows lists (native/moy_elf/moy_elf.h), an ordinal each."""
    import struct
    with open(path, "rb") as f:
        sects, names = _sections(f)
        if names >= len(sects):
            return ()
        off, size = sects[names][2:4]
        f.seek(off)
        strs = f.read(size)
        for nm, _t, off, size, _link, _es in sects:
            if strs[nm:nm + 10] == b".moy.rows\0":
                f.seek(off)
                return struct.unpack("<%dI" % (size // 4), f.read(size // 4 * 4))
    return ()


# A run's channels (moy_os.h, A GAME'S CHANNELS), and the rows that reach each
# (native/os_calls.json's ordinals).
CH_DATA, CH_SOUND, CH_SND, CH_PMEM, CH_FILES, CH_COLOURS = 1, 2, 4, 8, 16, 32
CH_ROWS = ((CH_DATA, (127,)), (CH_SOUND, (128, 138)), (CH_SND, (129,)), (CH_PMEM, (130,)),
           (CH_FILES, (131, 132, 133, 134)), (CH_COLOURS, (137, 140)))


def channels(cart, path):
    """The channels the run of native `cart` opens, a CH_* bit each: those
    its module at `path` calls a row of, whatever its manifest is, so a game
    has what it uses and pays for nothing it does not. A compiled cart's
    screen takes a frame of colours (CH_COLOURS) whichever it calls: its
    moy_present alone hands one over."""
    try:
        rows = elf_rows(path)
    except (OSError, ValueError):       # its load says why
        rows = ()
    out = CH_COLOURS if is_cart(cart) else 0
    for ch, calls in CH_ROWS:
        for r in calls:
            if r in rows:
                out |= ch
    return out


def read_buttons(inp, masks, out, order):
    """The buttons held and pressed this frame into out[0] and out[1], a bit
    each in `order`, the run's (libmoy's moy_button order, lua_ext.MOY_BUTTONS,
    start's name blank for a cart that does not take it): through `masks`, the
    input's button_masks bound once by the caller (None: it has none)."""
    if masks is not None:
        masks(order, None, out)
        return
    held = pressed = 0
    for i, name in enumerate(order):
        if inp.held(name):
            held |= 1 << i
        if inp.pressed(name):
            pressed |= 1 << i
    out[0] = held
    out[1] = pressed


# The keys typed that no frame message has carried yet, oldest first: a
# frame posts no message while the app has not read the last, and a key is
# one frame's, so it waits here for the next message (key_ring, key_sent).
KEYS_HELD = 8


def key_ring():
    """An empty ring of typed keys: [first, count, the keys...]."""
    return array("i", bytes(4 * (2 + KEYS_HELD)))


def key_sent(ring):
    """The ring's first key carried by a posted frame message."""
    if ring[1]:
        ring[0] = (ring[0] + 1) % KEYS_HELD
        ring[1] -= 1


def fill_words(ws, words, ptr, ring, lay=None, quiet=False):
    """An app's input words for this frame (IN_*), into the array('i')
    `words`; `ptr` a four-item list pointer_state fills, `ring` the keys
    typed and not yet sent (key_ring): this frame's joins it, and the
    oldest is the word; a press no message has carried keeps its edge, and
    once it lifts its place (moy_input.h's moy_input_cart_pointer); `lay`
    the (w, h, fs) its `_layout` was last told (the Player's), None for none.
    `quiet` (a run held aside) reads no pointer, key or step."""
    inp = ws.input
    try:
        if quiet:
            ptr[2] = 0
        else:
            pointer_state(inp, ptr)
    except Exception:  # noqa: BLE001 -- no pointer this frame, not a dead app
        ptr[2] = 0
    f = int(ptr[2])
    owed = 0 if quiet else words[IN_PTR] & P_CLICK
    if owed and not f & P_HELD:
        words[IN_PTR] = P_LIVE | P_CLICK
    else:
        words[IN_X] = int(ptr[0])
        words[IN_Y] = int(ptr[1])
        words[IN_PTR] = f | owed
    key = 0 if quiet else int(getattr(inp, "last_key", 0) or 0)
    if key and ring[1] < KEYS_HELD:
        ring[2 + (ring[0] + ring[1]) % KEYS_HELD] = key
        ring[1] += 1
    words[IN_KEY] = ring[2 + ring[0]] if ring[1] else 0
    words[IN_FACE] = run_face(ws)
    words[IN_SWAP] = 1 if getattr(ws.run.canvas, "swapped565", False) else 0
    room = run_room(ws.run)
    if room is None:
        words[IN_ROOM_X] = words[IN_ROOM_Y] = words[IN_ROOM_W] = words[IN_ROOM_H] = 0
    else:
        words[IN_ROOM_X] = room[0]
        words[IN_ROOM_Y] = room[1]
        words[IN_ROOM_W] = room[2]
        words[IN_ROOM_H] = room[3]
    if lay is not None:
        words[IN_LAYOUT_W] = lay[0]
        words[IN_LAYOUT_H] = lay[1]
        words[IN_LAYOUT_FS] = lay[2]
    if not quiet:
        add_steps(inp, words)


def add_steps(inp, words):
    """The frame's steps beyond its presses (the input table's `rep_word`, a
    byte a direction, and a held key's typing repeats) added to those
    `words` hold while their message waits unread (IN_REP, IN_KEYREP; a
    frame or two, so no byte carries); `sent` clears them."""
    rw = getattr(inp, "rep_word", 0)
    if rw:
        v = (words[IN_REP] + rw) & 0xFFFFFFFF
        words[IN_REP] = v - 0x100000000 if v >> 31 else v
    kn = getattr(inp, "key_repeats", 0)
    if kn:
        key = inp.repeat_key & 0xFFFF
        was = words[IN_KEYREP]
        words[IN_KEYREP] = key | (kn + (was >> 16 if was & 0xFFFF == key else 0)) << 16


def sent(words):
    """A posted frame message carried the press and the steps."""
    words[IN_PTR] &= ~P_CLICK
    words[IN_REP] = words[IN_KEYREP] = 0


# Why a native cart did not run here, as the shell says it: in words a kid
# reads, the chip it lacks a module for after them.
NO_MODULE = "it was built for another kind of console (it has no %s module)"


class RunInput:
    """The input a run's frame message carries, which a run held aside
    (`mute`, runtime/shell/procs.py) does not read."""

    _muted = False

    def mute(self, on):
        """Held aside while `on`: its frames carry no buttons, pointer or key."""
        self._muted = bool(on)

    def _input(self):
        """This frame's buttons into `_masks` (held, pressed), the presses
        joining those its next message carries, and an app's input words:
        none of them while it is muted."""
        out = self._masks
        if self._muted:
            out[0] = out[1] = 0
        else:
            read_buttons(self._ws.input, self._mask_of, out, getattr(self._ws.run, "buttons", None) or NO_START)
        self._pressed |= out[1]
        if self._words is not None:
            fill_words(self._ws, self._words, self._ptr, self._keys, self._lay, self._muted)
        return out


def stop_text(code, fault=None):
    """What the stop card says of a native game that ended with `code`, its
    fault record `fault` ((pid, name, cause, pc, addr), or None) beside it."""
    sig = code - 128 if code > 128 else 0
    if sig in SIGNALS:
        text = "native code stopped: %s, %s" % (SIGNALS[sig], WHAT[sig])
    else:
        text = "native code ended with status %d" % code
    if fault is not None:
        text += " (at 0x%x, address 0x%x, cause 0x%x)" % (fault[3], fault[4], fault[2])
    return text


class ElfRuntime:

    RUNNING = RUNNING

    def __init__(self, ws, engine):
        self.ws = ws
        self.engine = engine
        self.netted = set()             # the pids holding the network
        on_net = getattr(engine, "on_net", None)
        if on_net is not None:
            on_net(self._net)

    def _net(self, pid, hold):
        """A process's first socket (hold 1) or its end (0): the radio held
        under the process's pid until its end, and on the first hold the
        console's last-joined network asked for (the link is the rows' to
        wait for)."""
        ws = self.ws
        if hold:
            first = not self.netted
            self.netted.add(pid)
            if getattr(getattr(ws, "spine", None), "wifi_hold", None) is not None:
                ws.spine.wifi_hold(NET_TAG, pid)
                dial = getattr(getattr(ws, "cart_net", None), "dial", None)
                if first and dial is not None:
                    dial()
        elif pid in self.netted:
            self.netted.discard(pid)
            if getattr(getattr(ws, "spine", None), "wifi_release", None) is not None:
                ws.spine.wifi_release(NET_TAG, pid)

    def _flags(self, cart, net):
        import app_perms
        unsigned = app_perms.run_admits_unsigned(self.ws, cart)
        return ((getattr(self.engine, "NET", 1) if net else 0)
                | (getattr(self.engine, "UNSIGNED", 2) if unsigned else 0))

    def __call__(self, ns, src):
        """The cart in the Player as a game (A GAME, above)."""
        del src                         # a native cart has no source text
        ws = self.ws
        cart = ws.cart or {}
        if cart.get("type") in ("command", "service"):
            raise RuntimeError("a native %s runs in the Terminal" % cart["type"])
        told = {k: cart[k] for k in ("opened_kib", "room_kib") if cart.get(k) is not None}
        if getattr(self.engine, "VECTORS", 0):
            told["vectors"] = 1         # a module may use the chip's vector unit
        if getattr(ws, "front_wider", None) is not None:
            told["wide_frames"] = 1     # a frame larger than the screen is scaled whole
        if str(ws.carts_root).startswith("/sd/"):
            told["on_card"] = 1         # what it writes lies on a card, not in the chip's flash
        if cart.get("start"):           # the kernel's own Restart sets it (moy_game_boot.c)
            told["restarted"] = (ns.get("_moy_cfg") or {}).get("restarted", 0)
        if told:
            ns["_moy_cfg"] = dict(ns.get("_moy_cfg") or {}, **told)
        return ElfGame(self, ws, cart, ns.get("_moy_app"), ns.get("_moy_layout"), ns)

    def wants_layout(self, cart):
        """Whether the cart's module for this console exports `_layout`
        (`elf_defines`): a native app's responsive opt-in, answered before
        the canvas is chosen."""
        path = self.module(cart)
        if path is None:
            return False
        try:
            return elf_defines(path, "_layout")
        except (OSError, ValueError):
            return False

    def footprint(self, cart, w=320, h=240):
        """(total, block) a game's start takes: its module (its file bounds
        what loads), its `w` x `h` screen twice (the module's and the
        process's frame), at two bytes a pixel for an app, its thread's
        stack (an app's twice a game's), and what its module states it takes
        once it runs (cart_modules.py's `heap`), its largest block no part of
        `block` where the console makes it of pages; None with no module."""
        path = self.module(cart)
        if path is None:
            return None
        try:
            import os
            size = os.stat(path)[6]
        except OSError:
            return None
        canvas = getattr(getattr(self.ws, "run", None), "canvas", None)
        if canvas is not None:
            w, h = canvas.w, canvas.h
        app = cart.get("type") == "app"
        px = w * h * (2 if app else 1)
        stack = STACK * (2 if app else 1)       # moy_os_game's for an app
        heap, most, rom, least = (cart.get("heap") or (0, 0, 0, 0))[:4]
        total = size + 2 * px + stack + heap
        if rom:
            try:
                rom = min(rom, os.stat(cart["opened"])[6])
            except (KeyError, OSError):
                rom = 0
            if least >= rom:
                most = max(most, rom)           # one that needs it whole reads it into one block
            if least < rom:
                # What the ledger's drops could make room for, in pieces of
                # 64 KB, a megabyte kept back.
                room = self.memory()[0] + _mem.stats()[SPARE] - total
                rom = min(rom, max(least, (room - MIB) // 65536 * 65536))
                cart["opened_kib"] = rom // 1024
        pages = self.pages()
        if pages and most >= pages:
            most = 0
        return total + rom, max(size, px, stack, most)

    def fit(self, cart):
        """(need, need_block, free, largest): `footprint` against `memory`,
        or None with no module -- the Player's fit check (player_fit's
        `_cart_fit`)."""
        need = self.footprint(cart)
        if need is None:
            return None
        have = self.memory()
        return need[0], need[1], have[0], have[1]

    def hold(self, cart, fit):
        """The Player's reservation (moy_mem.h, THE RUNS) of `fit`, which it
        has, made larger by what more the cart's module plays better with
        (cart_modules.py's `heap`), where the ledger's drops leave half a
        megabyte beside it for the console: the run then reads it as
        cfg("room_kib"), else 0.

        Where a module's memory is no pages (an S3) part of what is free lies in
        pieces too small for its blocks, so caches are dropped for half a
        megabyte past `fit`, or a quarter: what they give, and no refusal."""
        if cart.get("heap") and not self.pages():
            if _mem.need(fit[0] + MIB // 2, fit[1]) or _mem.need(fit[0] + MIB // 4, fit[1]):
                _mem.need(fit[0], fit[1])
        more = (cart.get("heap") or (0,))[4:]
        if more and more[0]:
            held = _mem.need(fit[0] + more[0] + MIB // 2, fit[1]) and _mem.need(fit[0] + more[0], fit[1])
            cart["room_kib"] = more[0] // 1024 if held else 0

    def memory(self):
        """(free, largest block) of the memory a module and its frame take:
        a board's PSRAM (moy_elf.mem), the host's limit."""
        mem = getattr(self.engine, "mem", None)
        if mem is None:
            return 32 * 1024 * 1024, 32 * 1024 * 1024
        got = mem()
        return got[2], got[3]

    def pages(self):
        """The size from which a module's own memory is pages where PSRAM is
        free in pieces (moy_elf.mem's last), 0 where it is one block."""
        got = getattr(self.engine, "mem", tuple)()
        return got[4] if len(got) > 4 else 0

    def module(self, cart):
        """The path of the cart's module for this console, or None: its
        main's stem (`main` of `main.<chip>.elf` or `main.wasm`, `svc` of an
        app's service entry `svc.elf`) and this console's chip."""
        chip = self.engine.CHIP
        chips = cart.get("native") or ()
        if chip not in chips:
            return None
        main = cart.get("main") or ""
        stem = "main"
        if main.endswith(".wasm"):
            stem = main[:-5]            # a cart's module run (cart_modules.py)
        elif main.endswith(".elf"):
            stem = main[:-4]
            head, _, tail = stem.rpartition(".")
            if head and tail in chips:
                stem = head
        path = "%s/%s.%s.elf" % (cart["path"], stem, chip)
        try:
            open(path, "rb").close()
        except OSError:
            return None
        return path

    def command(self, cart, argv, roots=(), pid=0, bg_pid=0, budget_ms=0, net=False,
                run=None):
        """The cart's module run as `argv` in the shell session the door's
        crossing runs in (runtime/shell/sh_door.py), reaching the `roots`
        (store-relative folders) its permissions grant, with sockets when
        `net`, a module with no signature admitted when its consent admits
        one (app_perms.run_admits_unsigned), its app calls served for `run`
        (the bytes of its moy_app_run_t, None for none): (exit status,
        None), or (REFUSED, why) when it did not run."""
        path = self.module(cart)
        if path is None:
            return REFUSED, NO_MODULE % self.engine.CHIP
        joined = "".join(r + "\0" for r in roots) or None
        return self.engine.command(path, tuple(argv), joined, pid, cart.get("id") or "",
                                   bg_pid, budget_ms, self._flags(cart, net), run)

    def start(self, cart, argv, roots=(), pid=0, budget_ms=0, net=False, run=None):
        """command's run started as process `pid` and left running: (0,
        None), or (REFUSED, why)."""
        path = self.module(cart)
        if path is None:
            return REFUSED, NO_MODULE % self.engine.CHIP
        joined = "".join(r + "\0" for r in roots) or None
        return self.engine.start(path, tuple(argv), joined, pid, cart.get("id") or "",
                                 budget_ms, self._flags(cart, net), run)

    def service(self, cart, pid, run=None):
        """The cart's module started as service `pid` (native/moy_elf/
        moy_os.h, A SERVICE): its main on a task of its own, its app calls
        answered for `run` as command's are, hopping to the VM's task.
        None, or why it did not start."""
        path = self.module(cart)
        if path is None:
            return NO_MODULE % self.engine.CHIP
        return self.engine.service(path, pid, cart.get("id") or "", self._flags(cart, False),
                                   run)

    def stop(self, pid):
        """Service `pid` stopped: its descriptor hung up, killed (137) past
        its time. Its exit status, or -1 for no such service."""
        return self.engine.stop(pid)

    def reap(self):
        """[(pid, exit status)] of the services that ended: by themselves, or
        killed by the watchdog (moy_os_reap)."""
        return self.engine.reap()

    def figures(self, pid):
        """(bytes mapped, its wakes' cost in us) of live service `pid`, or
        None once it has ended."""
        got = self.engine.info(pid)
        if got is None:
            return None
        if isinstance(got, dict):
            return got["mapped"], got["cpu_us"]
        return got[4], got[5]

    def step(self, pid, max_ms):
        """Serve the run's session calls for `max_ms` at most: (RUNNING,
        None), or its exit status and None once it has ended."""
        return self.engine.step(pid, max_ms), None

    def cancel(self, pid):
        """End the run as Ctrl-C does: (130, None)."""
        return self.engine.cancel(pid), None


def _slot_frame(engine, canvas, ws):
    """The CartFrame that shows a game's screen to the glass (moycore_glue's
    SlotFrame), or None where the image has none."""
    try:
        from moycore_glue import SlotFrame
    except ImportError:
        return None
    return SlotFrame(engine, canvas.w, canvas.h, ws)


def make_elf_runtime(ws):
    """The native tier on a board, or None when the image carries none."""
    try:
        import moy_elf
    except ImportError:
        return None
    return ElfRuntime(ws, moy_elf)


class ElfGame(RunInput):
    """A native game's run in the Player (A GAME in this module's head)."""

    own_screen = True                   # it draws its screen whole: no run face, no field, no back
    _snd = _direct = False
    _sound = _pmem = None               # its queue of audio verbs and its cells, where it calls for them

    def __init__(self, rt, ws, cart, run, lay=None, ns=None):
        self._e = rt.engine
        self._ws = ws
        path = rt.module(cart)
        if path is None:
            raise RuntimeError(NO_MODULE % rt.engine.CHIP)
        canvas = ws.run.canvas
        player = ws.run.player
        # A run with no player (a wallpaper's) is a process of its own.
        self._own = player is None
        self.pid = _moy_play.begin(cart.get("id") or "cart", _moy_play.AT_OWN) \
            if self._own else player.pid
        self._title = cart.get("title") or "The game"
        self._w, self._h = canvas.w, canvas.h
        # Its event queue is the console's to open, as a WASI app's is: with
        # its app id, what it receives and its permissions (Scheduler._open).
        self._own_q = not _evq.has(self.pid) and _moybyte.WAKES.opener is not None
        if self._own_q:
            _moybyte.WAKES.opener(self.pid, False)
        self._app = cart.get("type") == "app"
        ch = channels(cart, path)
        depth = 2 if self._app and not is_cart(cart) else MIXED if ch & CH_COLOURS else 1
        # Its frames carry its input words and its seats.
        self._words = array("i", bytes(4 * WORDS))
        # A responsive app's surface rides its frame words (IN_LAYOUT_*).
        self._lay = list(lay) if lay is not None and self._app else None
        self._ptr = [0, 0, 0, 0]
        self._keys = key_ring()
        data = game_data(ws, cart, ns if ns is not None else {}) if ch & CH_DATA else None
        # Its frames from its screen to the glass, where the system canvas
        # shows a compiled cart's that way (a wallpaper's are the desk's):
        # the frame's scratch is made before the game starts, as a wasm
        # run's is (moycore_glue.WasmRun), so the game's own blocks are never
        # cut while the scratch's high hold has PSRAM's largest block.
        self.frame = None
        # A game that asks for a start of its own (cart_modules): the console
        # goes, and comes back to its library. Without one it plays here.
        if cart.get("start") and depth != 2 and not self._own:
            import game_boot
            if game_boot.wanted(cart, player):
                why = game_boot.start(ws, cart, path, rt._flags(cart, False) & 2, self._w,
                                      self._h, data, run_writable(cart),
                                      player.pace.resume_text(cart))
                print("PLAY boot: it plays beside the console: %s" % why)
        sc = getattr(ws, "sys_canvas", None)
        if depth == MIXED and not self._own and getattr(sc, "presents_frames", False):
            self.frame = _slot_frame(self._e, canvas, ws)
            if self.frame is not None:
                sc.frame_scratch(self.frame, self._w, self._h)
        # Its files are the store a wasm run's are (moycore_files.h).
        files = ch & CH_FILES
        writable = run_writable(cart) if files else None
        if ch & CH_SND:
            self._snd = self._snd_open(cart)
        why = self._e.game(path, self.pid, cart.get("id") or "", rt._flags(cart, False),
                           self._w, self._h, run, depth, data, cart.get("path") if files else None,
                           "\0".join(writable).encode() if writable else None,
                           self._snd[1] if self._snd else 0)
        data = None
        if why is not None:
            self._snd_close()
            if self.frame is not None:
                self.frame.close(getattr(ws, "comp", None))
                self.frame = None
            self._release()
            raise RuntimeError(why)
        self._direct = False
        self._sound = array("i", bytes(4 * SOUND_ROW * SOUND_MAX)) if ch & CH_SOUND else None
        self._pmem = array("i", bytes(4 * 256)) if ch & CH_PMEM else None
        # Its cart's own Pmem: at a close another cart may be the project.
        self._cells = getattr(ws.run.project, "pmem", None) if ch & CH_PMEM else None
        self._px = self._e.screen(self.pid)
        self._kept = (self._px, self._w, self._h, 1)
        self._kept565 = (self._px, self._w, self._h, 2)
        self._kind = 0                  # the kind of frame the screen holds (FRAME_*)
        self._run = 0                   # the kernel Player's run, from play_begin to the close
        self._tick = None
        if self.frame is not None:
            self.frame.attach(self.pid)
            ws.run.cart_frame = self.frame
        self._masks = [0, 0]
        self._mask_of = getattr(ws.input, "button_masks", None)
        self._seats = getattr(ws.input, "players", None)   # the router: a run's players
        self._player = player
        self._pressed = 0
        self._ms = 0                    # the time since the last frame message
        self._us = [0]                  # the microseconds not yet in a message (whole_ms),
        self._match_us = [0]            # and a match's
        self._prev = [0, 0]             # a match's players' buttons the last tick held
        self._shown = False
        # Its memory is the ledger's own (moy_os_u_take), so the run's
        # reservation goes down as its start takes it, on its own task, and
        # its first frame ends it (moy_os.c, begun).
        umode = getattr(self._e, "umode", None)
        self.takes = umode is not None and umode() is not None
        self.presented = 0              # the frames it has presented
        self.from_slot = False          # its frames are shown from `kept`
        self.owe = False                # the next draw puts `kept` in the canvas
        self._live = True
        self.draw_next = True
        self.init = None
        self.layout = self._set_layout if self._lay is not None else None
        self.update = self._update
        self.draw = self._draw

    def _set_layout(self, w, h, fs):
        """The next frame message's layout words (IN_LAYOUT_*)."""
        lay = self._lay
        lay[0] = w
        lay[1] = h
        lay[2] = fs

    def _input(self):
        """RunInput's, and the run's seats into its frame words (THE SEATS):
        in a match the two players' buttons its last advance applied, their
        presses this tick's edges; else with more than one player (Same
        screen) every player's from the router; player 0's the frame's own."""
        out = self._masks
        words = self._words
        np = self._player.netplay if self._player is not None else None
        pr = self._seats
        n = 1 if self._muted else 2 if np is not None else 1 if pr is None else pr.count()
        if n < 2:
            words[IN_PLAYERS] = 1
            return RunInput._input(self)
        if n > PLAYERS_MAX:
            n = PLAYERS_MAX
        order = getattr(self._ws.run, "buttons", None) or NO_START
        if np is not None:
            held = np.held
            prev = self._prev
            h = held[0]
            p = h & ~prev[0]
            prev[0] = h
        else:
            h, p = pr.button_masks(order, 0)
        out[0] = h
        out[1] = p
        self._pressed |= p
        words[IN_PLAYERS] = n
        k = IN_SEED + 1
        for i in range(1, PLAYERS_MAX):
            if i < n:
                if np is not None:
                    h = held[i]
                    p = h & ~prev[i]
                    prev[i] = h
                else:
                    h, p = pr.button_masks(order, i)
                words[k] = h
                words[k + 1] |= p
            else:
                words[k] = words[k + 1] = 0
            k += 2
        fill_words(self._ws, words, self._ptr, self._keys, self._lay, False)
        return out

    def lockstep_ready(self):
        """Whether the game has taken its last frame message: a match's next
        tick waits until it has (the Player's lockstep gate), so each of its
        frames is one tick on every console. While it has not, the console
        still serves its frames (moy_os_game_serve), so the present it makes
        before it reads the next one is not left waiting for room."""
        if not self._live or _evq.queued(self.pid) == 0:
            return True
        got = self._e.serve(self.pid, 0)
        if got == ENDED or got < 0:
            self._end()
            return True
        if got & FRAME_SHOWN:
            self._took(got)
        return False

    def _update(self, dt):
        if not self._live:
            return
        out = self._input()
        self._shown = False             # the call lets the last frame go
        np = self._player.netplay if self._player is not None else None
        words = self._words
        if np is None:
            tick = whole_ms(dt, self._us)
            words[IN_SEED] = 0
        else:
            # A match's ticks are whole frames of fixed dt (1/60 s: 16, 17,
            # 17, ...), counted from the match's own start, the same on both
            # consoles, and its frame starts the random stream from the
            # match's seed.
            tick = whole_ms(dt, self._match_us)
            words[IN_SEED] = np.frame_seed or 1
        self._ms += tick
        wait = tick * 1000
        if wait > WAIT_US_MAX:
            wait = WAIT_US_MAX
        words = self._words
        got = self._e.frame(self.pid, out[0], self._pressed, self._ms, wait, words)
        if got == ENDED or got < 0:
            self._end()
            return
        if got & FRAME_SENT:
            self._pressed = 0
            self._ms = 0
            key_sent(self._keys)
            sent(words)
            for k in range(IN_SEED + 2, WORDS, 2):
                words[k] = 0            # the seats' presses: sent
        if got & FRAME_SHOWN:
            self._took(got)
        if self._sound is not None:
            self._drain_sound()

    def _took(self, got):
        """A frame call's SHOWN frame: what the screen holds now."""
        self._shown = True
        self._kind = got & (FRAME_DIRECT | FRAME_PALETTE)
        self._direct = bool(got & FRAME_DIRECT)
        self.presented += 1
        f = self.frame
        if f is not None and not f.off:
            f.shown()

    def _drain_sound(self):
        """The audio verbs the game queued, onto the run's session as a Lua or
        wasm run's queue goes (lua_ext.drain_audio)."""
        q = self._sound
        n = self._e.game_sound(self.pid, q)
        if n > 0:
            drain_audio(self._ws.run.audio, SOUND_OPS,
                        (q[SOUND_ROW * i:SOUND_ROW * (i + 1)] for i in range(n)))

    def _snd_open(self, cart):
        """The game's own render-ahead stream into the speaker for its snd,
        as deep as the manifest's "audio_ring" asks, mixed beside every other
        open run's: (the audio module, the stream's id), else False."""
        try:
            import moy_audio
        except ImportError:  # an image without audio, a host without a compiler
            return False
        try:
            s = moy_audio.snd_open(int(cart.get("audio_ring") or 0))
        except (AttributeError, OSError, TypeError, ValueError):
            return False
        return (moy_audio, s) if s > 0 else False

    def _snd_close(self):
        snd = self._snd
        if snd:
            self._snd = False
            self._e.game_snd(self.pid, 0)
            snd[0].snd_close(snd[1])

    def pmem_off(self):
        """Its cart was deleted: the kernel's front saves it nowhere from here
        on (the console's own save asks `CartManager.writable`)."""
        off = getattr(_moy_play, "pmem_off", None)
        if off is not None and self._run:
            try:
                off(self._run)
            except RuntimeError:
                pass                    # the run is over

    def flush_pmem(self, whole=False):
        """The game's pmem image into the console's Pmem, if it moved, as a
        wasm run's (moycore_glue.MoycoreRun.flush_pmem); `whole`, as it
        is, moved or not: the run's end, after the kernel's front may have
        saved what moved while it had the run (THE NATIVE GAME IN FRONT). A
        game that left no image keeps the console's cells as they are."""
        img = self._pmem
        if img is None or not self._live:
            return False
        pmem = self._cells
        if pmem is None:
            return False
        got = self._e.game_pmem(self.pid, img)
        if got < 0 or (got != 1 and not whole):
            return False        # no image of its own (it only read), or none new
        for i in range(256):
            pmem.cell(i, int(img[i]))
        if whole:
            pmem.flush()
        return True

    def _stop(self):
        """The game's code stopped: its exit code. A game writes what it has
        left as it stops, with no screen to say that the storage refused it,
        so the shell says it (a full one takes the game's own note, and Retro's
        list says that)."""
        code = self._e.game_stop(self.pid)
        if self._e.unsaved():
            from notifications import NOTES, SHELL
            NOTES.post(SHELL, "Last save not kept",
                       "%s closed and its storage took no file. Is the card in?" % self._title)
        return code

    def _end(self):
        self._closing()
        self._live = False
        self._px = self._kept = self._kept565 = None
        code = self._stop()
        self._release()
        if code == 0:
            if not self._own:
                self._ws.input.cart_quit = True
            return
        fault = None
        faults = getattr(self._e, "faults", None)
        if faults is not None:
            for f in faults():
                if f[0] == self.pid:
                    fault = f
                    break
        raise RuntimeError(stop_text(code, fault))

    def kept(self):
        """(screen, w, h, depth) of the last frame the run presented, which
        its slot holds until the next tick's update (moy_screen_slot.h), or
        None before the first, and for a frame the canvas's words cannot
        take as they are: a palette frame, or a direct one on a byte-swapped
        wire."""
        if not self.presented or self._px is None:
            return None
        if self._app:
            return self._kept565
        if self._kind == FRAME_DIRECT and not getattr(self._ws.run.canvas, "swapped565", False):
            return self._kept565
        return self._kept if self._kind == 0 else None

    def _draw(self):
        if not (self._shown or self.owe) or self._px is None or not self.presented:
            return
        f = self.frame
        if f is not None and not f.off:
            self._shown = self.owe = False      # the composite takes it (cart_frame)
            return
        if self.from_slot and self.kept() is not None:
            return
        self.owe = False
        self._shown = False
        canvas = self._ws.run.canvas
        if getattr(canvas, "_bare", False):
            canvas.run_cover()
        if self._app:
            canvas.blit565(self._px, self._w, self._h, 0, 0)
        elif self._kind == 0:
            canvas.blit_indices(self._px, self._w, self._h, 0, 0)
        else:
            self._e.wire(self.pid, canvas._buf, getattr(canvas, "_stride", canvas.w),
                         canvas._wire, getattr(canvas, "swapped565", False))

    def mute(self, on):
        """Held aside, its frames go to its canvas, which its window shows;
        given back, to the glass from its screen again (a compiled run's
        WasmRun.mute)."""
        RunInput.mute(self, on)
        f = self.frame
        if f is not None and f.off != bool(on):
            f.off = bool(on)
            if on:
                f.settle()

    def play_begin(self, run, tick):
        """Hand the run to the kernel's Player, which launched `run` before
        this game started (`Pace.launch`): its input table, its audio
        session and its game (moy_play_program), so the kernel's front can
        take its frames (THE NATIVE GAME IN FRONT). Returns `play`, which
        the Player calls in place of its per-tick `update`; None for an app,
        a wallpaper's run, or an image whose Player has no native games --
        the game then ticks through `update`, and its close ends the run."""
        self._run = run                 # held to the close, which ends it, bound or not
        prog = getattr(_moy_play, "program", None)
        if not run or self._app or self._own or prog is None:
            return None
        ws = self._ws
        try:
            au = ws.run.audio
            _moy_play.bind(run, ws.input, int(getattr(au, "h", 0) or 0), tick)
            words = self._words
            fill_words(ws, words, self._ptr, key_ring(), None, True)
            # its pmem saved in front where the console persists it (Pmem.path)
            pm = getattr(getattr(ws.run.project, "pmem", None), "path", None) \
                if self._pmem is not None else None
            if not prog(run, self.pid, words, ws.run.canvas._wire, pm or None):
                return None
        except (RuntimeError, TypeError, ValueError, AttributeError) as exc:
            print("PLAY bind:", exc)
            return None
        self._tick = tick
        return self.play

    def play(self, n, dt, draw):
        """`n` ticks of `dt` on the console's frame, as `update` runs them."""
        t = self._tick
        for _ in range(n):
            t0 = _ticks_us()
            self._update(dt)
            if t is not None:
                t.note_tick(_ticks_diff(_ticks_us(), t0) / 1000000.0)

    def halt(self):
        """The game's code stopped, before its process ends: what it says as
        it goes (moy_notify: a save not kept) is still its process's."""
        if self._live:
            self._closing()
            self._live = False
            self._px = self._kept = self._kept565 = None
            self._stop()
            self._release()

    def close(self):
        self.halt()
        f = self.frame
        if f is not None:
            self.frame = None
            if self._ws.run.cart_frame is f:
                self._ws.run.cart_frame = None
            f.close(getattr(self._ws, "comp", None))
        run, self._run = self._run, 0
        if run:
            _moy_play.end(run)

    def _closing(self):
        """What the game handed over last, while its record holds it: its
        audio verbs and its pmem; its stream let go."""
        if self._sound is not None:
            self._drain_sound()
        self.flush_pmem(True)
        self._snd_close()

    def _release(self):
        if self._own_q:
            self._own_q = False
            _evq.close(self.pid)
        if self._own:
            self._own = False
            _moy_play.close(self.pid)
