# Map (grep -n a name to jump there):
#   cart_chunks                       a folderless Lua run's chunks
#   uitree_chunks                     the UI tree layer ahead of a cart that declares it
#   wants_layout                      a Lua cart's responsive opt-in
#   -- the frame seam, once for both Lua tiers  snap_shared, sync_view, drain_audio
#   snap_shared                       player two, the pointer and the clock into the cart
#   sync_view                         apply the cart's view() to the console
#   drain_audio                       play the queued audio on the run's session
#   -- what NOT to register on top of libmoy's table  put_scenes, install_handles
#   put_scenes                        hand the cart's scene texts to the run
#   install_handles                   register the int-handle half of the prelude
#   _install_moybyte                  a run's console calls and window events
#   end_handles                       a closed run's grants ended
"""What both Lua tiers share -- the object-verb glue, and the frame seam.

Several families of the moybyte cart API return objects: `make_layer` (a
Layer), `image` (a paint image), the placement verbs of #85/#109 (`scene`,
`actors` and the actor they hand out), and `open_editor` (#112, a text editor
over one document). No Lua runtime here marshals objects across its boundary --
moycore passes scalars and tuples, and the host's ctypes binding passes ints,
strings and tuples of ints -- so all of them solve it the same way: Lua
wrappers in the prelude that hide a handle from the cart. The placement rows
are plain Lua tables over C (native/moycore/moycore_scene.h); the editor is an
int handle into a Python registry, and a verb of it that answers a PAIR encodes
it as one string and splits it in Lua.

This module is that solution, once, for EVERY runtime: a second copy is how a
host runtime once registered the raw closures, whose Layer return marshalled to
nil, so a cart's `lay:spr(...)` died on "index a nil value".

The FRAME SEAM is the other half and the same argument: the snapshot slots, the
view declaration and the audio drain are what a Lua runtime does around every
tick, and they were written once per tier down to the guard comments. See
`snap_shared` below.

Canonical here in runtime/ like every other shared console module; the boards
and the web runner stage it by name. Pure source and closures: it imports
nothing at load (the UI tree layer's frozen chunks only when a cart declares
it), so it costs a frozen module and no runtime dependency.

Resident at the idle desk (#386): the Lua runtime the boot makes
(moycore_glue), the compiled runner (elf_run) and the Player bind its frame
seam at their import. The one large thing it makes, the joined prelude, is
made at each run's start (`prelude_handles`).
"""

# The chunks a Lua run hands `load()`: `_moy_pre` (the UI tree's layer, as
# (filename, text)), then, for a run with no folder (a script, a harness's
# bare project), main's text `src`, named "@cart" -- player_fit._lua_cart_line
# parses exactly that to mark the bad line (#24). A cart in a folder hands
# its run the folder instead (`src` None here), and the run's C loads its
# scripts there after these in the manifest's order (native/moy_play/
# moy_play.h, THE SCRIPTS), main's chunk named "@cart" and every other after
# its file, so a fault in a generated shim reads `p8.lua:412:` and never
# lands on the kid's line.
def cart_chunks(ns, src):
    out = [(text, "@" + name) for name, text in ns.get("_moy_pre") or ()]
    if src is not None:
        out.append((src, "@cart"))
    return out


# The UI tree API for Lua apps (runtime/run/uitree.lua): a cart that declares
# the extension "moybyte.uitree" gets the layer and its back end as its first
# scripts, so its own scripts find the tree's `ui` over the engine's: the back
# end, uitree_engine.lua, lowers each page into the C engine.
UITREE_EXT = "moybyte.uitree"
UITREE_FILE = "uitree.lua"
UITREE_BACK = "uitree_engine.lua"
UITREE_GAME = "uitree_game.lua"
_uitree_src = {}


def uitree_source(name=UITREE_FILE):
    """One of the layer's Lua files: a board image's frozen chunk (`uitree_lua`,
    tools/uitree_lua_freeze.py: the text raw-deflated, bytes that moycore
    inflates as it parses), else the file's text beside this module, read
    once."""
    src = _uitree_src.get(name)
    if src is None:
        try:
            import uitree_lua
            src = uitree_lua.SRC[name]
        except ImportError:
            here = __file__.rpartition("/")[0] or "."
            with open(here + "/" + name) as f:
                src = f.read()
        _uitree_src[name] = src
    return src


def uitree_chunks(cart, pre):
    """`pre` (the cart's scripts before main, as (name, text)) with the layer,
    a game's part of it (UITREE_GAME) where the cart is one, and its back end
    (UITREE_BACK) first when the cart declares UITREE_EXT; `pre` itself
    otherwise."""
    if UITREE_EXT not in (cart.get("extensions") or ()):
        return pre
    files = (UITREE_FILE, UITREE_GAME, UITREE_BACK) if cart.get("type") != "app" else (UITREE_FILE, UITREE_BACK)
    return [(f, uitree_source(f)) for f in files] + list(pre or ())


_LAYOUT_DEFS = ("function _layout(", "_layout = function", "_layout=function")
# The same, each as it starts a line of a script read as bytes (`_file_defines`).
_LAYOUT_LINES = (b"\nfunction _layout(", b"\n_layout = function", b"\n_layout=function")
_LAYOUT_KEEP = max(len(d) for d in _LAYOUT_LINES) - 1
_LAYOUT_PIECE = 256


def _file_defines(path):
    """Whether the script at `path` defines `_layout` at the start of a
    line, read a piece at a time into one buffer no larger than the file
    -- a script a lean load left in its folder (moy_carts.load), whose
    text the run reads as it parses and no launch holds. Each piece keeps
    the last bytes of the one before, so a definition across two reads is
    found. False where the file does not read."""
    keep = _LAYOUT_KEEP
    try:
        with open(path, "rb") as f:
            size = f.seek(0, 2)
            f.seek(0)
            buf = bytearray(keep + min(size, _LAYOUT_PIECE))
            into = memoryview(buf)[keep:]
            buf[keep - 1] = 10      # the file's start is a line's
            at = keep - 1
            while True:
                k = f.readinto(into)
                if not k:
                    return False
                end = keep + k
                for d in _LAYOUT_LINES:
                    if buf.find(d, at, end) >= 0:
                        return True
                for i in range(keep):   # the piece's tail, ahead of the next
                    buf[i] = buf[end - keep + i]
                at = 0
    except OSError:
        return False


def wants_layout(cart):
    """True when one of a Lua cart's scripts (`src_before`, main, then
    `src_after`) defines a global `_layout` at column 0 -- the responsive
    opt-in, Python's `system_api.wants_layout` for Lua: `function
    _layout(` or `_layout = function`. A probe of the source because the
    canvas is chosen before the VM opens; the run then calls `_layout` only
    where the global is a function, as it finds `_init` (moycore's
    `load`). The UI tree layer defines one, so a cart that declares it is
    responsive. A script the load left in its folder (its text None) is
    probed there, never read whole (`_file_defines`)."""
    if UITREE_EXT in (cart.get("extensions") or ()):
        return True
    main = cart.get("main") or "main.lua"
    texts = list(cart.get("src_before") or ())
    texts.append((main, cart.get("src")))
    texts += cart.get("src_after") or ()
    for name, text in texts:
        if text is None and cart.get("path"):
            if _file_defines(cart["path"] + "/" + name):
                return True
            continue
        if not isinstance(text, str):
            continue
        for d in _LAYOUT_DEFS:
            if text.startswith(d) or ("\n" + d) in text:
                return True
    return False


# libmoy's `moy_button` order (moy.h, SPEC.md 7.3). This is an ABI, not a
# preference: the snapshot hands moycore ONE integer per player and its h_btn
# does `(mask >> b) & 1` with `b` the enum value, so bit i means button i of
# THIS tuple and nothing else.
#
# It lives here, beside the rest of the runtime glue, because on 2026-08-13 it
# was "de-duplicated" into InputState.BUTTONS -- and the two tiers' BUTTONS then
# differed in ORDER as well as in length. The host's happened to start with
# libmoy's seven; the boards' started up/down/left/right. So every
# Lua cart on both boards ran with its d-pad rotated a quarter turn and `run`
# wired to nothing, for a day, silently: no crash, no failing test, and a
# controller permutation is not something a frame hash or an fps number can see.
#
# The lesson in the shape of the fix: a bit order is a property of the PROTOCOL,
# so it cannot be derived from whatever list a particular input class happens to
# keep its names in. InputState.button_masks() takes this tuple as an argument
# and has no opinion about ordering; tests/test_moy_button_order.py parses the
# enum out of moy.h and asserts the two still agree.
MOY_BUTTONS = ("left", "right", "up", "down", "a", "b", "run",
               "x", "y", "l", "r", "select", "start")
# A run's mask is packed in ITS order, the run's `buttons` (cart_api.cart_buttons,
# equal to MOY_BUTTONS for a cart whose "buttons" lists start): every other
# cart's has no name where start is, so the console's key never reaches it.
# NO_START is that order, for a run nothing has given one.
NO_START = MOY_BUTTONS[:12] + ("",)


# -- the frame seam, once for both Lua tiers ---------------------------------
#
# The glue (device/moycore_glue.py, every tier's Lua and compiled cart) and
# the runs beside it (a native game's, runtime/run/elf_run.py) do the same
# three things around every tick the kernel's Player does not run: fill the
# snapshot slots libmoy reads, apply the cart's view() declaration, and drain
# the audio queue through the api closures. Each resolves its ABI constants
# from its own module once, and the bodies are these.
#
# That is the same argument MOY_BUTTONS above records, applied one level up: a
# seam written twice diverges in the half nobody runs, and the d-pad incident
# is what a silent divergence in this file's subject matter looks like.
#
# `pointer_state` and `since_ms` are passed IN rather than imported, so this
# module keeps its one property: it imports nothing, costs a frozen module and
# drags no dependency onto a board or the wasm head.

SNAP_SLOTS = ("SNAP_BTN_P1", "SNAP_BTNP_P1", "SNAP_PLAYERS",
              "SNAP_TOUCH_X", "SNAP_TOUCH_Y", "SNAP_TOUCH_DOWN",
              "SNAP_TOUCH_MS", "SNAP_TIME_MS", "SNAP_FACE",
              "SNAP_ROOM_X", "SNAP_ROOM_Y", "SNAP_ROOM_W", "SNAP_ROOM_H",
              "SNAP_SLOT", "SNAP_KEY_EVENT", "SNAP_KEY_PRESS", "SNAP_MODS",
              "SNAP_BTN_P0", "SNAP_BTNP_P0", "SNAP_BTN", "SNAP_BTNP")

AQ_OPS = ("AQ_SFX", "AQ_MUSIC", "AQ_BEEP", "AQ_MUSIC_STOP", "AQ_SOUND_STOP",
          "AQ_VOLUME")


_READ = {}     # (mod, names) -> their values: an ABI module's constants never move


def _read_off(mod, names):
    got = _READ.get(names)
    if got is None or got[0] is not mod:
        got = _READ[names] = (mod, tuple(getattr(mod, name) for name in names))
    return got[1]


def snap_slots(mod):
    """The indices `snap_shared` writes, read off this tier's ABI module
    once."""
    return _read_off(mod, SNAP_SLOTS)


def audio_ops(mod):
    """The op codes `drain_audio` tests, read off this tier's ABI module
    once."""
    return _read_off(mod, AQ_OPS)


def snap_shared(s, inp, start, idx, pointer_state, out, since_ms, face=0,
                room=None, slots=None, order=NO_START):
    """EACH PLAYER, THE POINTER, THE SLOTS, THE CLOCK, THE FACE and THE ROOM,
    into the snapshot the tick will read.

    EACH PLAYER (#65): player 0's own buttons and player 1's, beside the
    union of every controller the caller has written. These slots exist in the C ABI and nothing filled them, so
    libmoy's `players()` answered 1 forever and a Lua cart could not have a
    second player at all -- the Python twin of the same cart fielded two tanks
    and the Lua one fielded one. The count is read through the router because a
    transport slot (a radio peer) lives there, not on the InputState; the fast
    path costs one dict test.

    THE POINTER, in the cart's own coordinates (moy_input.pointer_state). Same
    omission and the same consequence: the slot is in the C ABI, libmoy's
    touch() reads it, and nothing on either Lua tier ever wrote it -- so
    `touch()` answered nil for every Lua cart everywhere while the Python twin
    of the same cart had a pointer. The slot carries P_LIVE/P_HELD/P_CLICK as
    FLAGS, not a boolean: it is the only slot h_touch has, and touch() has to
    answer "is there one", "is it down" and "did it go down this frame" out of
    it. 0 is no pointer, which is what SPEC.md 7.3 means by nil.

    THE SLOTS: touch(1)..touch(4), the run's cart slots (`slots`, the
    Player's, moy_input.h's CART SLOTS) as x, y and the same flags, three
    words each from SNAP_SLOT; none in a linked match, where only buttons
    cross the radio.

    THE CLOCK: milliseconds since `start`, the run's `cart_start_ms` the
    Player stamped (`ticks._since_ms`), the base libmoy's time() adds the
    milliseconds inside the tick to -- the same clock a Python cart's time()
    reads. A None `start` leaves the slot as it was.

    THE FACE: how the run's `ui` frame draws, the Player's `ui_face()`
    (`run_face`): whether its surface is a window's body (the page's ground is
    then the window's), the desk's rows, the shell's look for a responsive
    app, and the font scale -- what native/moy_ui/moy_ui_run.c's RUN face
    reads to draw the page a Python app's frame draws.

    THE ROOM: the rect (x, y, w, h) the run's `ui` frame lies in, the
    Player's `ui_room()`: an app's content_rect(), below the host's bars; None,
    a game's, is a W of 0, the whole canvas.

    THE KEYS: the frame's key event (`inp.key_event`, its code and the
    modifiers held with it), the same again where it differs from the event
    the slot held the tick before (its press), and the modifiers held now
    (`inp.mods`): what an app's front reads as a Python app's reads its
    input's (`ui.key`, `ui.mods`); none in a linked match.

    moy_play.frame writes the same slots where the kernel's Player takes the
    run.
    """
    n = 1
    h0 = s[idx[19]]             # the union: all there is, alone
    p0 = s[idx[20]]
    h1 = p1 = 0
    pr = getattr(inp, "players", None)
    if pr is not None:
        n = pr.count()
        if n > 1:
            h0, p0 = pr.button_masks(order, 0)
            h1, p1 = pr.button_masks(order, 1)
    s[idx[17]] = h0
    s[idx[18]] = p0
    s[idx[0]] = h1
    s[idx[1]] = p1
    s[idx[2]] = n
    try:
        x, y, st, ms = pointer_state(inp, out)
        s[idx[3]] = int(x)
        s[idx[4]] = int(y)
        s[idx[5]] = int(st)
        s[idx[6]] = int(ms)
    except Exception:  # noqa: BLE001 -- no pointer this frame, not a dead cart
        s[idx[5]] = 0
    k = idx[13]
    off = slots is None or getattr(inp, "netplay_live", False)
    for i in range(4):
        w = i * 4
        s[k] = 0 if off else slots[w + 1]
        s[k + 1] = 0 if off else slots[w + 2]
        s[k + 2] = 0 if off else slots[w + 3]
        k += 3
    if start is not None:
        s[idx[7]] = since_ms(start)
    s[idx[8]] = int(face)
    x, y, w, h = room if room else (0, 0, 0, 0)
    s[idx[9]] = int(x)
    s[idx[10]] = int(y)
    s[idx[11]] = int(w)
    s[idx[12]] = int(h)
    ev = mods = 0
    if not getattr(inp, "netplay_live", False):
        ev = int(getattr(inp, "key_event", 0) or 0)
        mods = int(getattr(inp, "mods", 0) or 0)
    s[idx[15]] = ev if ev != s[idx[14]] else 0
    s[idx[14]] = ev
    s[idx[16]] = mods


def run_face(ws):
    """`snap_shared`'s face for the run in front: its Player's `ui_face()`,
    the window bit alone where the run has no Player."""
    player = getattr(ws.run, "player", None)
    if player is not None:
        return player.face.ui_face()
    return 1 if getattr(ws, "windowed_chrome", False) else 0


def run_room(run):
    """`snap_shared`'s room for `run` (procs.Run): its Player's `ui_room()`,
    None where the run has no Player."""
    player = getattr(run, "player", None)
    return player.face.ui_room() if player is not None else None


def cfg_blob(cfg):
    """A config dict as the "key\\0value\\0" table the cart's cfg() reads
    (native/moycore/moycore_run.c): a string without its quotes, a boolean as
    1/0, a number as config.json spells it; a list, a dict or None is no
    value. The host's bindings build it here; the boards' moycore builds the
    same table from the dict in C (modmoycore.c's cfg_put)."""
    out = bytearray()
    for k, v in sorted((cfg or {}).items()):
        if isinstance(v, bool):
            text = "1" if v else "0"
        elif isinstance(v, int):
            text = "%d" % v
        elif isinstance(v, float):
            text = "%.7g" % v
        elif isinstance(v, str):
            text = v
        else:
            continue                   # a list/dict/None is not a value
        out += str(k).encode() + b"\0" + text.encode() + b"\0"
    return bytes(out)


def sync_view(ws, view, last):
    """Apply the cart's view() to the console; returns the view now in force.

    libmoy owns the verb (SPEC.md 6 core) and records the declaration; the
    console still has to ACT on it -- the run's `view` is what the WM
    composites from. So this reads the recording instead of the cart crossing
    into Python to set it, which is the whole point of the verb moving into
    core. Checked per frame because the spec allows a cart to change its region
    at runtime, and skipped when unchanged, so a cart that declares once pays
    one comparison.
    """
    if view == last:
        return last
    try:
        ws.run.view = view
    except Exception:  # noqa: BLE001 -- a console without the field is fine
        pass
    return view


def drain_audio(au, ops, queue):
    """Play the queued audio commands on the run's session `au` (an
    audio_session.AudioSession, or None: no audio), one kernel call per
    command, in the queue's order. `queue` yields rows indexable as
    (op, a, b, c, d): sfx's are n, chan, offset, length.
    """
    if au is None:
        return
    sfx, music, beep, music_stop, sound_stop, volume = ops
    for row in queue:
        op, a, b = row[0], row[1], row[2]
        try:
            if op == sfx:
                au.sfx(a, b, row[3], row[4])
            elif op == music:
                au.music(a, bool(b))
            elif op == beep:
                au.beep(a, b / 1000.0)
            elif op == music_stop:
                au.music_stop()
            elif op == sound_stop:
                au.sound_stop(None if a < 0 else a)
            elif op == volume:
                au.volume(a)
        except Exception:  # noqa: BLE001 -- one bad command is not the frame
            pass

# -- what NOT to register on top of libmoy's table ---------------------------
#
# Every runtime registers the cart's api namespace on top of libmoy's verb
# table, minus these two sets. They lived TWICE until 2026-08-15 -- in
# moycore_glue (staged to both boards and the wasm head) and in lua_host --
# with 46 names agreeing by hand and nothing in the tree comparing them. That
# is the same shape as MOY_BUTTONS above, and it fails the same silent way: a
# name present in one copy and missing in the other does not raise, it just
# registers a Python trampoline OVER libmoy's C for that verb. The cart runs.
# Either the host stops testing what the board runs, or the board quietly takes
# a per-verb slowdown with nothing pointing at a cause -- which is exactly the
# shape of the three moycore regressions CLAUDE.md records.

#
# NOT a tripwire, which is the distinction that decides it. The staging
# closure's HOST_ONLY / NEVER_ON_A_BOARD tables are deliberately kept as twins
# of board.toml (tests/test_staging_closure.py) because they exist to go RED
# when somebody removes a denial -- derive those from the denials and removing
# one removes its own assertion. Nothing asserts anything about the names
# below; they are operational data both runtimes READ, and their failure mode
# is divergence, which is the thing one definition removes.

# The names libmoy's own binding installs -- SPEC.md's verb table. Registering
# any of them would SHADOW a C function with a trampoline, the opposite of the
# point of moycore.
#
# This is a DENY list, not an allow list, and the inversion is deliberate: what
# is stable and enumerable is the set of names libmoy OWNS (SPEC.md's table,
# versioned by spec revision). moybyte's own side is open -- a new cart verb, a
# test harness's `trace`, an app-specific hook -- and an allow list silently
# drops whatever nobody remembered to add to it. It WAS an allow list until an
# extra verb went missing from it. Erring toward registering is also the safe
# direction: an extra global a cart never calls costs one closure, where a
# missing one is a nil-call crash.
#
# Note what is NOT "moybyte's superset" here: SPEC.md 10 defines `layers`
# (make_layer/draw_layer/background) and `viewport` (view) as STANDARD
# extensions, and 6 made view + background core -- so libmoy installs both and
# ours must not shadow them (view costs nothing now: libmoy records it and
# moycore.view() reads it back; background is a clear libmoy does itself).
LIBMOY_VERBS = frozenset((
    # SPEC.md 6 draw + state
    "cls", "pix", "line", "rect", "rectb", "circ", "circb", "print",
    "camera", "clip", "pal", "palt", "tri", "trib", "sspr", "tline",
    "spr", "map", "mget", "mset",
    # fillp, oval/ovalb, sget/sset, fget/fset (SPEC.md 6, 7.1). The Python tier
    # has its own twins of all of them now, which is exactly why these are
    # denied: registering one would shadow libmoy's C with that trampoline.
    "fillp", "oval", "ovalb", "sget", "sset", "fget", "fset",
    # 7 input, 8 audio, 9 misc
    "btn", "btnp", "players", "time", "pmem", "cfg", "rnd", "srand", "flr", "quit",
    "sfx", "music", "beep", "music_stop", "sound_stop", "volume",
    "touch", "key", "keyp", "textmode",
    # core since the layers promotion
    "view", "background",
    "menuitem",                            # SPEC.md 9: its rows are the state's
    # 9.1, the cart's files (native/moycore/moycore_files.h)
    "read", "write", "erase", "list",
))

# Names moybyte owns that still must NOT be registered, each for its own reason.
#
# make_layer/draw_layer/image/Image are object-valued, and objects do not cross
# any of these bindings -- moy_lua passed scalars, moycore passes scalars and
# tuples, the host's ctypes binding passes ints, strings and tuples of ints.
# They ride install_handles + prelude_handles() below instead, and an image's
# table reaches spr/sspr (`spr(image("bg"), x, y)`) through moycore_lua.c's C
# wrappers of libmoy's pair.
#
# The placement verbs (#214) are the prelude's Lua over the run's C
# (moycore_scene.h): scene()/load_scene()/actors() answer a LIST of row
# tables, and draw_scene draws them. A trampoline registered over any of them
# would replace the prelude's. In a cart that requires `moybyte.world` the
# event world's C verbs replace some of them after the prelude
# (moycore_world.h).
#
# libmoy installs make_layer/draw_layer as CORE since moy-spec b9dbba1
# (2026-08-19): they stopped being SPEC.md 10 extensions because a verb that
# degrades truthfully belongs in core. Its versions return nil when the host
# supplies no Display seam -- verified on the unix build. Moybyte's prelude
# REPLACES them (it runs through moycore.exec before the cart loads), because
# ours are object-valued and actually composite. That override is deliberate,
# not an oversight: a moybyte cart never sees the degrading form.
NOT_REGISTRABLE = frozenset((
    "make_layer", "draw_layer", "image",   # object-valued: prelude + handles
    "Image",                               # a constructor, likewise
    "scene", "load_scene", "actors",       # rows of actors: prelude + C
    "touching", "move_actor", "move_actor_to", "remove_actor", "draw_scene",
    "add_actor",
    "open_editor",                         # an editor handle: prelude + handles
    "on_net",                              # takes a function: prelude + handles
    "_minimise", "_restore", "moy_action", "moy_open",   # the state's own (LUA_EVENTS)
    "moy_menu",                            # ...its tick calls it (moycore_lua_menu)
    "list_files",                          # Python's name for libmoy's `list`
))

# The superset names a Lua run answers in C (native/moycore/moycore_superset.h),
# so a frame that calls them makes no crossing: registering the namespace's
# Python over them would shadow the C with a trampoline.
NATIVE_NAMES = frozenset(("col",))

# The app ABI's names a Lua run's state holds in C (native/moy_app/moy_app_lua.h):
# a Lua app's role binding over the role table, opened with the state for the
# run the Player bound, so the namespace's Python faces of them are never
# registered. `themes` and `files.badge` are the Python face's own tables,
# which cross as text (`install_handles`, PRELUDE_APP). A run's `moybyte`
# table is the one a Lua service holds, in C (native/moycore/
# moycore_moybyte.h): LUA_OWN, the messages, the wakes and the log, the
# kernel's under the run's process; and LUA_RUN_CALLS, the console calls,
# each the moybyte module's verb run as the run's process and gated where it
# is served, as a Python app's (`__moybyte_call`).
# GENERATED by tools/gen_os_table.py from native/os_calls.json. Do not edit.
LUA_ROLE_NAMES = ("theme", "set_theme", "files", "open_app", "prefs", "clipboard")
LUA_RUN_CALLS = ("notify", "open_with", "share", "award", "progress", "pick", "service_start", "service_stop", "service_running", "status_panel", "name", "key_make", "key_public", "key_shared", "clock", "lobby", "menuitem", "match_digest")
LUA_OWN = ("send", "on", "every", "after", "cancel", "log", "at")
# END GENERATED
ROLE_NAMES = frozenset(LUA_ROLE_NAMES + ("themes",))


def layer_restore(bind, canvas, run):
    """Hand a Lua run the screen canvas's layer restore state (device_canvas's
    `_lrs`) through the run's `bind`: its native draw_layer then shares the
    canvas's prediction, which the canvas's sync_back kicks while `_lrs_run`
    names the run. A canvas with no state leaves the run on libmoy's copy."""
    lr = getattr(canvas, "_lrs", None)
    bind(lr)
    if lr is not None:
        canvas._lrs_run = run


def layer_restore_end(canvas, run):
    """The run is over: its canvas stops kicking for it."""
    if getattr(canvas, "_lrs_run", None) is run:
        canvas._lrs_run = None


# The prelude in two chunks, because moycore takes only one of them.
#
# Under moy_lua every verb is a registered Python trampoline, so both
# apply. Under moycore the SPEC verbs are libmoy's own C functions, and
# rnd/flr are among them -- shadowing a lua_CFunction with a Lua one there
# would be a pessimisation AND a semantic change (libmoy's rnd draws from the
# console's rng, which is the thing the spec pins). So PRELUDE_FASTMATH is
# moy_lua's alone; the handles prelude (`prelude_handles`) is shared, and shared
# as SOURCE rather than as a second copy, so a fix to the layer wrappers cannot
# land on one runtime and miss the other.
PRELUDE_LAYERS = """
do
  local layer_new, layer_canvas = __layer_new, __layer_canvas
  local layer_verb, layer_blit, image_h = __layer_verb, __layer_blit, __image_handle
  __layer_new, __layer_canvas = nil, nil
  __layer_verb, __layer_blit, __image_handle = nil, nil, nil
  local setmt, type = setmetatable, type
  -- The methods every layer shares, what a Lua cart's layer answers: every
  -- drawing verb, and the draw STATE that scopes it -- libmoy's own
  -- LAYER_VERBS (native/moycore/libmoy/moy_lua.c), the set moy-spec's players
  -- give a layer; tests/test_lua_layers.py holds the two lists equal. Each is
  -- the screen's verb, libmoy's C, run against the layer's canvas `__c`
  -- (native/moycore/moycore_layers.h), so a layer's camera, clip and palettes
  -- are its own and nothing per call crosses into Python; `spr` and `sspr`
  -- also draw a paint image (moycore_lua.c's wrappers). Each one sets `__e`,
  -- which tells draw_layer the pixels moved since it last looked.
  local Layer = {}
  Layer.__index = Layer
  for _, name in ipairs({"cls", "pix", "line", "rect", "rectb", "circ", "circb",
                         "oval", "ovalb", "print", "camera", "clip", "pal", "palt",
                         "fillp", "spr", "map", "tri", "trib", "sspr", "tline"}) do
    Layer[name] = layer_verb(_ENV[name])
  end
  function make_layer(w, h)
    w, h = w or W, h or H
    local id = layer_new(w, h)
    if id == nil then return nil end        -- the console declined (SPEC.md 6)
    return setmt({ __id = id, __c = layer_canvas(), W = w, H = h }, Layer)
  end
  function draw_layer(l, cx, cy)
    layer_blit(l.__c, cx or 0, cy or 0, l.__e)
    l.__e = nil
  end
  local cache = {}
  function image(name)
    local t = cache[name]
    if t ~= nil then
      if t == false then return nil end
      return t
    end
    local h = image_h(name)
    if h < 0 then
      cache[name] = false
      return nil
    end
    t = { __img = h }
    cache[name] = t
    return t
  end
  -- The two verbs of libmoy's whose Moybyte forms take less or more than the
  -- spec's (docs/moy_cart_api.md): background() clears the backdrop and
  -- background(image) paints one, textmode() is textmode(true).
  local backdrop, colour, typing = __backdrop, background, textmode
  __backdrop = nil
  function background(x)
    backdrop(nil)
    if type(x) == "table" then
      local l = make_layer()
      if l == nil then error("background: no memory for the picture", 2) end
      l:spr(x, 0, 0)
      backdrop(function() draw_layer(l, 0, 0) end)
    elseif x ~= nil then
      colour(x)
    end
  end
  function textmode(on)
    typing(on == nil or on)
  end
end

do
  -- The placement API (#85/#109) for Lua carts, #214. A scene row is a plain
  -- table -- a.tag / a.tile / a.x / a.y / a.flip / a.flags, the same names the
  -- Python rows carry. The scene texts are the run's, parsed in C
  -- (native/moycore/moycore_scene.h's __scene_rows), and the live world is
  -- these tables: actors()/touching()/move_actor()/remove_actor()/add_actor()
  -- are Lua over it and draw_scene() is C over it, so no row crosses into
  -- Python.
  --
  -- The rules are widgets.Scenes' and SceneWorld's: scene(name) answers a
  -- named scene's rows without switching the active one, each scene parsed
  -- once a run and its rows shared (a fresh sequence each call); the world is
  -- copies of the ACTIVE scene's rows, made at its first use and again after
  -- each load_scene. A run holds at
  -- most 256 live actors (docs/history/kernel_cartpath_2026-10.md §9 decision 5).
  local scene_names, scene_rows, draw_rows = __scene_names, __scene_rows, __draw_scene
  __scene_names, __scene_rows, __draw_scene = nil, nil, nil
  local floor, tremove, type, pairs = math.floor, table.remove, type, pairs
  local setmetatable, tostring, error = setmetatable, tostring, error
  -- A row takes any field a cart gives it (hero.vy = 0), as a Python Actor
  -- does; reading one never set is an error, as Python's AttributeError is.
  -- __index runs only for an absent key, so a row's own fields cost nothing.
  local ROW = { __index = function(_, k)
    error("actor has no field '" .. tostring(k) .. "'", 2)
  end }
  local names = scene_names()
  local known = {}
  for i = 1, #names do known[names[i]] = true end
  local active = names[1]
  local parsed = {}

  local function rows(n)
    local got = parsed[n]
    if got == nil then
      got = scene_rows(n)
      for i = 1, #got do setmetatable(got[i], ROW) end
      parsed[n] = got
    end
    return got
  end

  local function snapshot(src, tag)
    local out, n = {}, 0
    for i = 1, #src do
      local r = src[i]
      if tag == nil or r.tag == tag then
        n = n + 1
        out[n] = r
      end
    end
    return out
  end

  function scene(name)
    local n = name
    if n == nil then n = active end
    if n == nil then return {} end
    return snapshot(rows(n))
  end

  local live = nil

  function load_scene(name)
    if name ~= nil and known[name] then
      active = name
      live = nil
      return snapshot(rows(name))
    end
    return {}
  end

  local function world()
    if live == nil then
      local src = active ~= nil and rows(active) or {}
      if #src > 256 then
        error("actors: the scene holds " .. #src .. " actors, past a run's 256", 3)
      end
      live = {}
      for i = 1, #src do
        local r = src[i]
        local fl = {}
        if type(r.flags) == "table" then
          for k, v in pairs(r.flags) do fl[k] = v end
        end
        live[i] = setmetatable({ tag = r.tag, tile = r.tile, x = r.x, y = r.y,
                                 flip = r.flip, flags = fl }, ROW)
      end
    end
    return live
  end

  function actors(tag)
    return snapshot(world(), tag)
  end

  local function overlap(a, b)
    return a.x < b.x + 8 and b.x < a.x + 8 and a.y < b.y + 8 and b.y < a.y + 8
  end

  function touching(a, b)
    if a == nil then return false end
    if type(b) == "table" then return overlap(a, b) end
    local w = world()
    for i = 1, #w do
      local o = w[i]
      if o ~= a and o.tag == b and overlap(a, o) then return true end
    end
    return false
  end

  -- int() truncates toward zero, as SceneWorld's move does.
  local function itrunc(v)
    if v >= 0 then return floor(v) end
    return -floor(-v)
  end

  function move_actor(a, dx, dy)
    if a == nil then return end
    a.x, a.y = itrunc(a.x + dx), itrunc(a.y + dy)
  end

  function move_actor_to(a, x, y)
    if a == nil then return end
    a.x, a.y = itrunc(x), itrunc(y)
  end

  function remove_actor(a)
    if a == nil then return end
    local w = world()
    for i = 1, #w do
      if w[i] == a then
        tremove(w, i)
        return
      end
    end
  end

  function add_actor(tag, tile, x, y)
    local w = world()
    if #w >= 256 then
      error("add_actor: a run holds at most 256 live actors", 2)
    end
    local a = setmetatable({ tag = tostring(tag), tile = itrunc(tile),
                             x = itrunc(x), y = itrunc(y), flip = 0, flags = {} }, ROW)
    w[#w + 1] = a
    return a
  end

  function draw_scene()
    draw_rows(world())
  end
end
"""

PRELUDE_EDITOR = """
do
  -- The EDITOR HANDLE (#112, docs/theme_and_shell_2026-11.md §10) for Lua carts. Same
  -- route as a layer: an int handle Python-side, a wrapper table here, and only
  -- numbers and strings across the boundary. The two verbs that answer a PAIR
  -- -- tap and save -- encode it as one comma-joined string and split it here,
  -- because a pair holding a string crosses moycore and not the host binding,
  -- whose tuples carry ints only.
  --
  -- Defined ONLY when the cart earned it. `open_editor` rides the `files`
  -- permission; without it there is no trampoline and therefore no global, so a
  -- Lua cart that reaches for it dies on a nil call -- the same answer a Python
  -- cart gets from a NameError, which is the whole point of the gate.
  local ed_open, ed_draw, ed_tap = __ed_open, __ed_draw, __ed_tap
  local ed_focus, ed_key, ed_do = __ed_focus, __ed_key, __ed_do
  local ed_save, ed_scroll, ed_settext = __ed_save, __ed_scroll, __ed_settext
  __ed_open, __ed_draw, __ed_tap = nil, nil, nil
  __ed_focus, __ed_key, __ed_do = nil, nil, nil
  __ed_save, __ed_scroll, __ed_settext = nil, nil, nil
  local find, sub, tonum = string.find, string.sub, tonumber

  local function pair(s)
    local e = find(s, ",", 1, true)
    if e == nil then return s, nil end
    return sub(s, 1, e - 1), sub(s, e + 1)
  end

  local function flag(v)
    if v == nil or v then return 1 end
    return 0
  end

  if ed_open ~= nil then
    function open_editor(name, mode)
      local id = ed_open(name or "", mode or "")
      if id < 0 then return nil end
      local e = { __id = id }
      function e:draw(x, y, w, h, scale)
        ed_draw(self.__id, x, y, w, h, scale or 1)
      end
      function e:tap(x, y, click)
        local got = ed_tap(self.__id, x, y, flag(click))
        if got == "" then return nil end
        local verb, arg = pair(got)
        if verb == "check" then return verb, tonum(arg) end
        if verb == "caret" then return verb, nil end
        return verb, arg
      end
      function e:focus(on) return ed_focus(self.__id, flag(on)) == 1 end
      function e:key(code) return ed_key(self.__id, code or 0) == 1 end
      function e:save(soft)
        local ok, why = pair(ed_save(self.__id, soft and 1 or 0))
        return ok == "1", why
      end
      function e:caret()
        local r, c = pair(ed_do(self.__id, "caret"))
        return tonum(r), tonum(c)
      end
      function e:scroll(rows, cols)
        ed_scroll(self.__id, rows or 0, cols or 0)
      end
      function e:set_text(body) ed_settext(self.__id, body or "") end
      for _, v in ipairs({"focused", "can_undo", "can_redo", "undo", "redo",
                          "select_all", "copy", "cut", "paste", "dirty",
                          "can_run", "run"}) do
        e[v] = function(self) return ed_do(self.__id, v) == 1 end
      end
      for _, v in ipairs({"text", "badge", "name", "mode"}) do
        e[v] = function(self) return ed_do(self.__id, v) end
      end
      function e:close() ed_do(self.__id, "close") end
      return e
    end
  end
end
"""

PRELUDE_APP = """
do
  -- The app names whose answers are the console's Python tables: `themes()`
  -- (the installed panel themes, crossing as lines) and `files.badge(name)`,
  -- each only where the run's permissions name its role.
  local themes_text, badge = __themes, __files_badge
  __themes, __files_badge = nil, nil
  if themes_text then
    local gmatch = string.gmatch
    function themes()
      local t = {}
      for n in gmatch(themes_text(), "[^\\n]+") do t[#t + 1] = n end
      return t
    end
  end
  if files and badge then files.badge = badge end
end
"""

PRELUDE_MOYBYTE = """
do
  -- A run's window events (Player.window_event, moycore.call): its own
  -- global of the event's name, where it defines one; a granted item
  -- crosses as a table whose read and write reach the grant.
  local gread, gwrite = __grant_read, __grant_write
  __grant_read, __grant_write = nil, nil
  local function grant(t)
    if type(t) ~= "table" then return nil end
    local h = t.h
    t.h = nil
    function t.read() return gread(h) end
    function t.write(_, data)
      if data == nil then data = _ end
      return gwrite(h, data)
    end
    return t
  end
  function __moybyte_event(name, ...)
    local fn = _G[name]
    if type(fn) ~= "function" then return end
    if name == "moy_open" then return fn(grant((...))) end
    return fn(...)
  end
end
"""

PRELUDE_NET = """
do
  -- A multiplayer cart's `net.send(data)` and `on_net(fn)` (docs/moy_cart_api.md,
  -- Multiplayer), where the run's permissions grant them: a message crosses
  -- as JSON, the shape the link carries it in (runtime/run/players.py), so
  -- a table goes as an array or an object.
  local send = __net_send
  __net_send = nil
  if send then
    local type, tostring, pairs, next, concat = type, tostring, pairs, next, table.concat
    local format, byte, gsub = string.format, string.byte, string.gsub
    local function esc(c) return format("\\\\u%04x", byte(c)) end
    local function put(v, out)
      local t = type(v)
      if t == "table" then
        if v[1] ~= nil or next(v) == nil then
          out[#out + 1] = "["
          for i = 1, #v do
            if i > 1 then out[#out + 1] = "," end
            put(v[i], out)
          end
          out[#out + 1] = "]"
        else
          local sep = "{"
          for k, x in pairs(v) do
            out[#out + 1] = sep
            put(tostring(k), out)
            out[#out + 1] = ":"
            put(x, out)
            sep = ","
          end
          out[#out + 1] = "}"
        end
      elseif t == "string" then
        out[#out + 1] = '"' .. gsub(v, '[%c"\\\\]', esc) .. '"'
      elseif t == "number" or t == "boolean" then
        out[#out + 1] = tostring(v)
      else
        out[#out + 1] = "null"
      end
    end
    local handler
    net = {}
    function net.send(data)
      local out = {}
      put(data, out)
      send(concat(out))
    end
    function on_net(fn)
      handler = fn
      return fn
    end
    function __net_msg(m)
      if handler then handler(m) end
    end
  end
end
"""

PRELUDE_FASTMATH = """
do
  -- #66 M0: rnd/flr as pure Lua. The registered trampolines cost a full
  -- upcall for what is one arithmetic op; shadowing them here (after the
  -- register loop, before the cart) makes them VM-local. rnd's PRNG changes
  -- from Python's to Lua's -- rnd is random, no cart may depend on the
  -- stream. time() deliberately STAYS a trampoline: it reads live input
  -- state (cart_start_ms) in MicroPython's 30-bit ticks domain, and no cart
  -- calls it hot enough to pay for a second clock.
  local mrandom, mfloor = math.random, math.floor
  function rnd(n) return mrandom() * (n or 1.0) end
  function flr(x) return mfloor(x) end
end
"""

_PRELUDE = (PRELUDE_LAYERS, PRELUDE_EDITOR, PRELUDE_APP, PRELUDE_MOYBYTE, PRELUDE_NET)


def prelude_handles():
    """Everything the handle registry backs, as the Lua chunks every runtime
    runs in order alongside one `install_handles` call (`run_prelude`). Each
    piece is a `do ... end` block of its own, so none needs the others'
    text, and each is a frozen string as written: a run's start makes none
    (joined, the text was 11 KB of heap the desk held for no run, #386)."""
    return _PRELUDE


def run_prelude(exec_chunk):
    """Run `prelude_handles()` through a VM's `exec_chunk(src, name)`, in
    order: the first error it answers, else None."""
    for src in prelude_handles():
        err = exec_chunk(src, "prelude")
        if err:
            return err
    return None


# Moybyte's extensions a compiled cart imports from (native/moycore/
# moycore_wasm_ext.h), bit i the i-th; moycore_run.h's MOYCORE_EXT_NAMES.
WASM_EXTS = ("moybyte.scenes", "moybyte.images", "moybyte.prefs", "moybyte.world")


def wasm_exts(cart):
    """The bits of WASM_EXTS a compiled cart's manifest declares: its imports
    from those modules are the cart's to make, and the scenes and paint images
    are handed to a run that declares theirs (`put_wasm_media`)."""
    declared = (cart or {}).get("extensions") or ()
    mask = 0
    for i, name in enumerate(WASM_EXTS):
        if name in declared:
            mask |= 1 << i
    return mask


def put_wasm_media(ns, exts, image_put, scene_put):
    """Hand a compiled run the paint images' and scenes' texts its
    moybyte.images and moybyte.scenes imports read, where its manifest
    declares them (`exts`, wasm_exts's bits), as a Lua run is handed them."""
    if exts & 2:
        imgs = ns.get("_moy_images") if hasattr(ns, "get") else None
        for name in (imgs or ()):
            blob = imgs[name]
            if isinstance(blob, (str, bytes, tuple)):
                image_put(name, blob)
    if exts & 9:                        # the event world's world_load_scene reads them too
        put_scenes(ns, scene_put)


def put_scenes(ns, put):
    """Hand the cart's scene texts to a run that parses them in C
    (native/moycore/moycore_scene.h), in the order the namespace's Scenes keeps,
    so the first is the default active scene. The Scenes object is the run's
    copy of the Editor's placement, unsaved edits included
    (`ProjectStore.play_world`). Before the prelude."""
    scenes = ns.get("_moy_scenes") if hasattr(ns, "get") else None
    if scenes is None:
        return
    for name in scenes.names:
        text = scenes.raw(name)
        if isinstance(text, (str, bytes)):
            put(name, text)


def install_handles(ns, reg, call=None):
    """Register the int-handle half of `prelude_handles()` that is Python's: the
    editor handle (#112), for a cart that earned `open_editor`, the app names
    over the Python face's tables, the console calls of the run's `moybyte`
    table and its window events. Return the list that PINS the run's
    editors and its grants for its lifetime; hand it to `end_handles` at
    close.

    `reg` is the runtime's own register verb (`moycore.register`), `call`
    the run's `call(fn, args)` (moycore.call: its global `fn` with the
    values of a JSON array), through which a window event reaches the
    state; a run with none hears none. The run's `moybyte` table itself is
    C (native/moycore/moycore_moybyte.h, `moycore.own`), its wakes the
    kernel's, and the layers, paint images and scenes are the run's C on
    every tier (native/moycore/moycore_lua.c, moycore_scene.h): nothing of
    them is registered."""
    pins = []
    _install_editor(ns, reg, pins)
    _install_app(ns, reg)
    _install_moybyte(ns, reg, call, pins)
    _install_net(ns, reg, call)
    return pins


def end_handles(pins):
    """A run's close: the grants it was handed go with it."""
    for p in pins or ():
        if isinstance(p, _RunEvents):
            p.end()


def _moybyte_mod():
    import moybyte as mod
    return mod


class _RunEvents:
    """The window events one Lua run hears in its own state, each through
    `call` with its arguments as one JSON array, a granted item as the
    object PRELUDE_MOYBYTE makes the table the run's `moy_open` takes."""

    def __init__(self, call, json):
        self.call = call
        self.json = json
        self.grants = {}

    def event(self, name, args):
        """Window event `name` to the state's own global of that name."""
        out = [name]
        for a in args:
            if hasattr(a, "read") and hasattr(a, "mime"):
                h = len(self.grants) + 1
                self.grants[h] = a
                a = {"h": h, "mime": a.mime, "mode": a.mode, "name": a.name, "url": a.url}
            out.append(a)
        err = self.call("__moybyte_event", self.json.dumps(out))
        if err and err != "the run has closed":
            raise RuntimeError(err)

    def read(self, h):
        """`__grant_read`: granted item `h`'s contents, as text."""
        g = self.grants.get(h)
        d = g.read() if g is not None else None
        return d.decode("utf-8", "replace") if isinstance(d, (bytes, bytearray)) else d

    def write(self, h, data):
        """`__grant_write`: `data` into granted item `h`."""
        g = self.grants.get(h)
        return bool(g.write(data)) if g is not None and data is not None else False

    def end(self):
        self.grants.clear()


# The window events a Lua app hears in its own state (Player.window_event).
LUA_EVENTS = ("_minimise", "_restore", "moy_action", "moy_open")


def _moybyte_call(verb, text):
    """`__moybyte_call`: the moybyte module's verb `verb` with the values of
    the JSON array `text`, as the calling process; one function every run
    registers."""
    mod = _moybyte_mod()
    fn = getattr(mod, verb, None) if verb in LUA_RUN_CALLS else None
    if fn is None:
        return None
    try:
        import json as _json
        r = fn(*_json.loads(text))
    except Exception as exc:  # noqa: BLE001 -- refused: the OS log says why
        mod.log(mod.ERR, "moybyte.%s: %s: %s" % (verb, type(exc).__name__, exc))
        return None
    return r if r is None or isinstance(r, (bool, int, str)) else None


def _install_moybyte(ns, reg, call, pins):
    """The console calls of a run's `moybyte` table, one dispatch over the
    moybyte module's own verbs, which act as the calling process
    (`__moybyte_call`, which `moycore.own` takes into the table's C), and
    the window events where the run has `call`: the namespace's
    `_moy_events`, which `Player.window_event` hands each of LUA_EVENTS."""
    reg("__moybyte_call", _moybyte_call)
    if call is None:
        return
    import json as _json
    rw = _RunEvents(call, _json)
    pins.append(rw)
    reg("__grant_read", rw.read)
    reg("__grant_write", rw.write)
    if hasattr(ns, "__setitem__"):
        ns["_moy_events"] = rw


def _install_net(ns, reg, call):
    """A multiplayer run's `net` (PRELUDE_NET), where the namespace holds the
    Player's gated backend: a sent message is the JSON text the prelude
    made, and each message the Player pumps reaches the state's
    `__net_msg` through `call`, before its `_update` as on the Python tier."""
    net = ns.get("net") if hasattr(ns, "get") else None
    if net is None or call is None:
        return
    import json as _json
    reg("__net_send", lambda text: net.send(_json.loads(text)))

    def _deliver(m):
        err = call("__net_msg", _json.dumps([m]))
        if err and err != "the run has closed":
            raise RuntimeError(err)
    net.on_message(_deliver)


def _install_app(ns, reg):
    """The two app names a Lua run answers from the Python face's tables
    (PRELUDE_APP): registered only where the namespace holds them, so a run
    without the role has neither."""
    themes = ns.get("themes")
    if callable(themes):
        reg("__themes", lambda: "\n".join(themes()))
    files = ns.get("files")
    if files is not None:
        reg("__files_badge", lambda name: files.badge(str(name)))


# The verbs the prelude reaches through ONE `__ed_do` trampoline: no arguments,
# and an answer that is already a scalar. Split by what they answer, because
# Lua compares the booleans against 1 and takes the strings as they are.
_ED_FLAGS = ("focused", "can_undo", "can_redo", "undo", "redo", "select_all",
             "copy", "cut", "paste", "dirty", "can_run", "run")
_ED_TEXTS = ("text", "badge", "name", "mode")


def _install_editor(ns, reg, pins):
    """The editor handle's int-handle half (#112).

    Registered only when the cart's manifest earned `open_editor`, so a Lua
    cart without the grant has no global rather than one that answers nil --
    see PRELUDE_EDITOR. `pins` is the same list the layers ride: it keeps the
    handles alive for the run and drops them with it."""
    open_editor = ns.get("open_editor")
    if open_editor is None:
        return
    editors = []

    def _ed_open(name, mode):
        # "" is the PARAMETERLESS form -- a document has a name, so the empty
        # string cannot collide with one, and the trampoline speaks scalars.
        ed = open_editor(str(name) or None, str(mode) or None)
        if ed is None:
            return -1
        editors.append(ed)
        pins.append(ed)
        return len(editors) - 1

    def _ed_draw(h, x, y, w, ht, scale):
        editors[int(h)].draw(int(x), int(y), int(w), int(ht), int(scale))

    def _ed_tap(h, x, y, click):
        got = editors[int(h)].tap(int(x), int(y), bool(int(click)))
        if got is None:
            return ""
        return got[0] + "," + ("" if got[1] is None else str(got[1]))

    def _ed_focus(h, on):
        return 1 if editors[int(h)].focus(bool(int(on))) else 0

    def _ed_key(h, code):
        return 1 if editors[int(h)].key(int(code)) else 0

    def _ed_do(h, verb):
        ed = editors[int(h)]
        if verb == "caret":
            row, col = ed.caret()
            return str(row) + "," + str(col)
        if verb in _ED_TEXTS:
            return str(getattr(ed, verb)())
        if verb in _ED_FLAGS:
            return 1 if getattr(ed, verb)() else 0
        if verb == "close":
            ed.close()
        return 0

    def _ed_save(h, soft):
        ok, why = editors[int(h)].save(soft=bool(int(soft)))
        return ("1," if ok else "0,") + str(why)

    def _ed_scroll(h, rows, cols):
        editors[int(h)].scroll(int(rows), int(cols))

    def _ed_settext(h, body):
        editors[int(h)].set_text(str(body))

    reg("__ed_open", _ed_open)
    reg("__ed_draw", _ed_draw)
    reg("__ed_tap", _ed_tap)
    reg("__ed_focus", _ed_focus)
    reg("__ed_key", _ed_key)
    reg("__ed_do", _ed_do)
    reg("__ed_save", _ed_save)
    reg("__ed_scroll", _ed_scroll)
    reg("__ed_settext", _ed_settext)
