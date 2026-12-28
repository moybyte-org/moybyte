"""A play frame allocates NOTHING on the Python heap.

While a compiled cart plays, the console's own Python runs around it every
frame -- the frame loop, the inputs, the dev channel, the Player and its tick
model, the glue, the compositor hand-off. Whatever that path allocates becomes
garbage, and on the boards garbage is paid for in COLLECTIONS: a whole-heap
mark and sweep that stops the frame, and the compiled cart's sound with it.
On a T-Deck under Doom (2026-09-30) the free heap filled in about a minute and
a half and every collection outlasted the sound the stream queues, so the
speaker ran dry each time (#158 has the numbers). None of it was the cart's:
every byte was the console's frame.

So this boots the REAL T-Deck desktop -- `moy_runtime.run_desktop`, the shared
boot spine, the kernel's frame loop (`moy_loop`), the Workstation, the Player, `moycore_glue`'s
WasmRun with its CartFrame hand-off -- on the desktop MicroPython built in the
BOARDS' model (32-bit words, REPR_C, single floats, threads under one GIL: see
`make unix-micropython`), with its hardware replaced underneath by fakes that
return what the C returns in the shapes the C returns them. It runs a compiled
cart, lets it warm up, and then counts `gc.mem_alloc()` across whole loop frames.

THE GIL IS PART OF THE MODEL. The console's input poller is a thread that
mutates the keyboard object while the frame loop runs, and a board's threads
take turns under one GIL. The unix port's default is parallel threads with no
GIL, and on that build the poller and the loop corrupt each other's maps and
collections free what the other thread holds: a segfault or a lost attribute
mid-boot, with the driver reporting nothing. `tests/unix_mp.py` refuses a
board-model binary that is not under a GIL.

WHAT IT PINS. The frames allocate nothing -- with nothing held, with a
button held down, with a background service due every frame (the
kernel's service upcall, runtime/system/scheduler.py's tick and the wake),
beside an asyncio service asleep in the shell's loop (runtime/system/aio.py),
and with a notification's banner over the game (runtime/system/notifications.py) --
over windows long enough to take in two PERF periods and a
T-Deck diag tick (net of a thread's straddling block, see SLACK). The console boots in kid mode (PERF DIAG off,
the default), where nothing periodic is formatted, printed or ringed (owner
call 2026-09-30), so there is no frame that is allowed to allocate. The `perf`
skill lists the idioms that allocate on a board while reading as free; a dozen
of them were on this path at once. The work the console runs on the wall
clock (the battery's read, the task manager's accounting) is made due and
measured on its own as well: how many of its periods a window spans depends
on how fast the machine runs the window's frames.

It then runs Notes, the app cart on the public UI API, with a note open: idle
it paints nothing and allocates nothing, and typed into, one key every fourth
frame (the edit itself handed in between frames, as shell_bench types), the
frame each key paints allocates nothing either -- the verbs, the editor
handle's draw, the host's bar and the Player's app frame included.

Then it opens the shell's restyled apps on the UI tree -- Appearance,
Storybook, Get Carts over an in-memory shelf, My Art -- each idle and with its
content dragged, three swipes through the real pointer path. Idle, an app
allocates nothing, and My Art's drag frames are the engine's shift frames.

Then Settings' Achievements page (docs/history/look_2026-10.md step 32), idle at its
top and idle again swiped to its end: it allocates nothing either way.

Then, on a console booted under the windowed tier (a run of its own), a
window dragged across the desk by its title strip: a drag frame allocates
only the answers the drag moved (DESK_DRAG_FRAME). On the same console, played
by touch, a game full screen with the touch pad beside it allocates nothing,
still or with the pad's stick held over.

Then the home, idle: the launcher's input and frame path with nothing pressed
paints nothing and allocates nothing. Then its carousel gliding a card and
back: a moving frame (the band's pass) and the settle allocate nothing
(HOME_BAND_FRAME), and the carousel at rest draws nothing. Then a finger on
its Games tab, over a shelf of the kid's games: the carousel flung over
cards it meets for the first time (HOME_SWIPE_FIRST, what they keep) and
again over the cards it has met (HOME_SWIPE_FRAME, nothing), and the icons
arrangement dragged up its rows and flung (ICONS_SWIPE_MEDIAN). Then over a
live wallpaper: a frame allocates nothing (HOME_LIVE_FRAME), and dragged
across no more than the cart's own touch answers (TOUCH_ANSWER).

Then the bar's popovers a handheld opens, the clock's month and the control
center: open and idle, a popover allocates nothing; stepped as its keys step
it, no more than on today's verbs (POPOVER_STEPS).

THE CLOCK. The console's frame is handed one slot of the T-Deck's 60 fps cap as
its dt, whatever the frame cost (the driver's FRAME_S), and an input is given a
fixed number of frames. A glide, a coast and a swipe's release velocity then
take the same frames on a machine of any speed, so a check that counts which
frames moved, shifted or rested counts the same everywhere. The bar's wall
clock is held at one minute, so its turning lands on no measured frame. The
idle and typing windows alone are timed (WINDOW_MS), for the periodic work they
take in.

WHEN IT FAILS. Something on the frame path allocates again, and the per-frame
deltas are printed. What names the LINE is a MicroPython whose gc_alloc and
gc_free charge each block to the Python line running (the code state's ip,
with MICROPY_PY_SYS_SETTRACE for the current-code-state pointer and its frame
objects switched off); the commit that added this file says how it was built.
"""

import hashlib
import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from tools.wasm_module import format_version
from unix_mp import require_unix_mp, runtime_tree

ROOT = Path(__file__).resolve().parent.parent
TDECK = ROOT / "firmware" / "lilygo_t_deck_plus_mainline"
P4 = ROOT / "firmware" / "esp32_p4_wifi6_touch_lcd_7b"

# -- the hardware under the T-Deck's modules ----------------------------------
#
# Each returns what its C counterpart returns, in the same SHAPE, because the
# shape is what allocates: a function returning a small int or a bool costs
# nothing, one returning a tuple or a memoryview costs a heap object.

FAKES = {
    "moy_lcd.py": '''
WIDTH = 320
HEIGHT = 240
BAND_ROWS = 32
BOUNCE_SLOTS = 2
BYTE_SWAP = True
_fbs = []
_arms = [0]


def init(nfbs=2):
    del _fbs[:]
    for _ in range(nfbs):
        _fbs.append(bytearray(WIDTH * HEIGHT * 2))


def nfbs():
    return len(_fbs)


def fb(i):
    return memoryview(_fbs[i])


def show(i):
    return None


def kick(i):
    return None


def drain():
    return True


def pending():
    return False


def sd_guard(on):
    return None


def backlight(on):
    return None


def fold_fence():
    return None


def fold_snap_fence():
    return None


def disarm_fold(i):
    return True


def arm_fold_snap(live, live_off, scratch, vw, vh, sx, sstride, ox, oy, scale):
    return True


def arm_fold_frame(frame, fmt, lut, scratch, gw, gh, sx, sy, vw, vh, ox, oy,
                   scale, rects, canvas):
    _arms[0] += 1
    return 0


def frame_arms():
    return _arms[0]


def fold_stats():
    return (0, 0, 0, 0)


def snap_stats():
    return (0, 0, 0, 0, 0, 0)


def pump_stats():
    return (0, 0, 0, 0, 0, 0, 0, 0, 0)


def stats():
    return (0, 0, 0, 0)
''',
    "fake_machine.py": '''
KBD = bytearray(5)          # the keyboard C3's raw matrix, as the test sets it


class Pin:
    IN = 0
    OUT = 1
    PULL_UP = 2
    IRQ_FALLING = 4
    IRQ_RISING = 8

    def __init__(self, n, mode=None, pull=None, value=None):
        self._v = 1

    def irq(self, handler=None, trigger=None):
        return None

    def value(self, v=None):
        return self._v


class ADC:
    """The battery's gauge (device/battery.py): a cell resting at 3.8 V
    behind the T-Deck's 100k/100k divider."""
    ATTN_11DB = 3

    def __init__(self, pin, atten=None):
        pass

    def read_uv(self):
        return 1900000


class I2C:
    def __init__(self, *a, **k):
        pass

    def readfrom(self, addr, n):
        return bytes(n)

    def readfrom_into(self, addr, buf):
        if len(buf) == 5:
            buf[:] = KBD
        else:
            buf[0] = 0

    def readfrom_mem(self, addr, reg, n, addrsize=8):
        return bytes(n)

    def readfrom_mem_into(self, addr, reg, buf, addrsize=8):
        for i in range(len(buf)):
            buf[i] = 0

    def writeto(self, addr, buf):
        return len(buf)

    def writeto_mem(self, addr, reg, buf, addrsize=8):
        return None


def reset():
    raise SystemExit("reset")
''',
    "moy_alloc.py": '''
MEMORY_DMA = 8
MEMORY_INTERNAL = 2048
MEMORY_SPIRAM = 1024


def alloc(size, caps=MEMORY_SPIRAM):
    return memoryview(bytearray(size))


def malloc_dma(size, caps=MEMORY_DMA):
    return memoryview(bytearray(size))


def free(view):
    return None


def stats():
    return (0, 0)
''',
    "moy_wasm.py": '''
CHIP = "xtensa"
FORMAT = "@FORMAT@"


def footprint(mem, size):
    return (mem + size, mem)


def mem():
    return (0, 0, 0, 64 << 20, 32 << 20)


def fit(folder, main, pages):
    return (pages * 65536 + 3, pages * 65536, 64 << 20, 32 << 20)
''',
    # The real moycore for everything a desktop build has, and for the compiled
    # run what a board's C does: open the console (a Lua VM holding no cart
    # stands in for the engine) and hand over ONE re-aimed frame view. The
    # cart's store reads are C (moycore's files, over moy_files) and never
    # reach Python.
    "moycore_shim.py": '''
_frame = bytearray(320 * 240)
_view = memoryview(_frame)
_state = [False]
_real = [None]


def run_begin(fb, w, h, wire, sheet, cells, mw, mh, snap, aq, pmem, cfg, flags,
              vm, app, cart):
    # A compiled run is a Lua state with no script here: its folder is its
    # world's alone (moycore_files.h), which the scripts' resolve would read
    # as a Lua cart's.
    if not vm and isinstance(cells, int):
        cells = None
    return _real[0].run_begin(fb, w, h, wire, sheet, cells, mw, mh, snap, aq,
                              pmem, cfg, flags, True, app, cart if vm else None)


def wasm_open(path, main, pages, chip, format, swapped, allow_unsigned=False,
              writable=None, ring=0, app=None, layout=None, exts=0):
    return None


def tick(dt, draw=True):
    return _real[0].tick(dt, draw)


def take_frames(on, palette=True):
    _state[0] = bool(on)


def frame(lut):
    return _view if _state[0] else None


def frame_kept():
    return False


def frame_settle():
    return None


def frame_presented(kept=None, off=0):
    return None


def install(real, mod):
    mine = {}
    for k in ("run_begin", "wasm_open", "tick", "take_frames", "frame",
              "frame_kept", "frame_settle", "frame_presented"):
        mine[k] = getattr(mod, k)
    for k in dir(real):
        if not k.startswith("__"):
            setattr(mod, k, getattr(real, k))
    for k in mine:
        setattr(mod, k, mine[k])
    mod.WASM = 1
    mod.TICK_DRAW = 1
    _real[0] = real
''',
}

DRIVER = r'''
import sys
import gc
import json
import _thread
import time
ROOT = @ROOT@
sys.path.insert(0, ROOT + "/stage")
sys.path.insert(0, ROOT + "/fakes")
DONE = _thread.allocate_lock()
DONE.acquire()


def _no_idle_collect():
    """The console's own collection of a stale heap off (`Workstation.
    heap_tidy`): in a window that counts bytes it gives back 32 KB at once,
    which hides what the frames before it made."""
    import console
    console.HEAP_STALE = 1 << 30


def _frames(loop, ms, held, least=0):
    """What each loop frame allocates, over `ms` and at least `least` frames."""
    import fake_machine
    fake_machine.KBD[0] = 0x02 if held else 0      # "w": the up button
    from gc import mem_alloc
    out = []
    t0 = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), t0) < ms or len(out) < least:
        a = mem_alloc()
        loop.step()
        out.append(mem_alloc() - a)
    return out


def measure(loop):
    _no_idle_collect()
    import fake_machine
    ws = loop.ws
    for _ in range(30):
        loop.step()
    title = ws.home.launch_named("Frame Probe")
    for _ in range(60):
        loop.step()
    info = {"title": title, "error": str(ws.cart_error),
            "frame": ws.run.cart_frame is not None,
            "top": ws.wm.top_kind()}
    # A first run unlocks an achievement, and its toast paints over the game
    # for a few seconds: an event, not the steady frame. Let it end.
    t0 = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), t0) < 10000:
        now = time.ticks_ms()
        if not (ws.toast_until and time.ticks_diff(ws.toast_until, now) > 0):
            break
        loop.step()
    for _ in range(30):                  # the held key's first edges, settled
        fake_machine.KBD[0] = 0x02
        loop.step()
    fake_machine.KBD[0] = 0
    for _ in range(30):
        loop.step()
    gc.collect()
    gc.disable()
    info["diag"] = bool(getattr(ws, "diag_live", False))
    info["idle"] = _frames(loop, @WINDOW_MS@, False, @MIN_FRAMES@)
    _frames(loop, 100, True)             # the press edge itself may allocate
    info["held"] = _frames(loop, @WINDOW_MS@, True, @MIN_FRAMES@)
    gc.enable()
    background(loop, info)
    asleep(loop, info)
    music(loop, info)
    net(loop, info)
    banner(loop, info)
    periodic(loop, info)
    notes(loop, info)
    code(loop, info)
    apps(loop, info)
    achievements(loop, info)
    home(loop, info)
    editor(loop, info)
    status_panel(loop, info)
    status_page(loop, info)
    popovers(loop, info)
    print("RESULT " + json.dumps(info))


BG = """
import moybyte
n = [0]
def tick():
    n[0] += 1
moybyte.every(1, tick)
"""


def background(loop, info):
    """The play frame again with a background service due every frame: the
    kernel's service upcall, the scheduler's tick, the guard and the wake."""
    import scheduler
    pid = scheduler.SCHED.start({"id": "t.bg", "title": "bg", "src": BG,
                                 "permissions": []})
    for _ in range(30):
        loop.step()
    gc.collect()
    gc.disable()
    info["bg"] = _frames(loop, @WINDOW_MS@, False, @MIN_FRAMES@)
    gc.enable()
    p = scheduler.SCHED.procs[pid]
    info["bg_ran"] = p.ns["n"][0] if p.ns else -1
    scheduler.SCHED.stop(pid)


AIO = """
import asyncio
n = [0]
async def main():
    while True:
        n[0] += 1
        await asyncio.sleep(60)
asyncio.run(main())
"""


def asleep(loop, info):
    """The play frame again beside an asyncio service asleep in the shell's
    loop (runtime/system/aio.py): the loop's wake looks at it every POLL_MS.
    A pass that steps a task is the task's work and allocates the loop's own
    (MicroPython's run_until_complete makes two tuples a pass)."""
    import scheduler
    pid = scheduler.SCHED.start({"id": "t.aio", "title": "aio", "src": AIO,
                                 "permissions": []})
    for _ in range(30):
        loop.step()
    gc.collect()
    gc.disable()
    info["aio"] = _frames(loop, @WINDOW_MS@, False, @MIN_FRAMES@)
    gc.enable()
    p = scheduler.SCHED.procs[pid]
    info["aio_ran"] = p.state
    scheduler.SCHED.stop(pid)


class _Face:
    """The media face as a station playing on: this binary has no
    moy_media, so the stamp is still and counts its reads."""

    def __init__(self):
        self.reads = [0]
        self.n = {"state": "playing", "paused": False, "src": "http://x/s.mp3",
                  "station": "", "title": "Dayvan Cowboy", "entry": 0,
                  "entries": 1, "volume": 60, "at": 0, "len": 0}

    def now(self):
        return dict(self.n)

    def stamp(self):
        self.reads[0] += 1
        return 12345

    def play(self, src, label=None):
        pass

    def stop(self):
        pass

    def volume(self, v=None):
        return 60


def music(loop, info):
    """The play frame again with Music's station playing on behind it, Music
    having played it (the app built, as its first run builds it, so the
    stream's section and status item are the app's): its poll every
    POLL_MS finds the stamp still."""
    import music_app
    loop.ws.app("jukebox")
    s = music_app.STREAM
    f = _Face()
    s.face = f
    s.play("radio", "Groove Salad", "http://x/s.mp3")
    for _ in range(30):
        loop.step()
    gc.collect()
    gc.disable()
    r0 = f.reads[0]
    info["music"] = _frames(loop, @WINDOW_MS@, False, @MIN_FRAMES@)
    info["music_polls"] = f.reads[0] - r0
    gc.enable()
    info["music_item"] = s.item is not None
    s.stop()
    s.face = None


class _NetHost:
    """The browser console's webhost as the bar's item reads it: serving,
    a page with the console."""

    serving = True
    browsing = True
    port = 80

    def url(self):
        return "http://192.168.1.151/"


class _NetServer:
    """moy_ssh as ssh_service reads it: a connection served."""

    def in_session(self):
        return True

    signed_in = in_session

    def who(self):
        return ""


def net(loop, info):
    """The play frame again with the browser console and SSH serving, each
    with someone connected (the status item lit, its rows described before
    the window): a frame reads what they say and finds it still."""
    import net_item
    import ssh_service
    import status_items
    ws = loop.ws
    was = ws.webhost
    ws.webhost = _NetHost()
    ssh_service._N = _NetServer()
    ssh_service._state["serving"] = True
    net_item.NET.attach(ws)
    for _ in range(30):
        loop.step()
    gc.collect()
    gc.disable()
    info["net"] = _frames(loop, @WINDOW_MS@, False, @MIN_FRAMES@)
    gc.enable()
    it = net_item.NET.item
    info["net_item"] = it is not None and it.state == status_items.ON
    ssh_service._state["serving"] = False
    ssh_service._N = None
    ws.webhost = was
    loop.step()
    info["net_gone"] = net_item.NET.item is None


POSTER = """
import moybyte
def post():
    moybyte.notify("Ana: are you coming?", "by the lake", "heart", (), 2)
moybyte.after(0, post)
moybyte.every(60000, lambda: None)
"""


def banner(loop, info):
    """The play frame again under a notification's banner: a service posts
    (outside the window), and the frames measured are the game's with the
    banner over them."""
    import scheduler
    import notifications
    pid = scheduler.SCHED.start({"id": "t.mesh", "title": "Mesh", "src": POSTER,
                                 "permissions": ["notifications"]})
    for _ in range(30):
        loop.step()
    info["banner_posted"] = notifications.NOTES.up() is not None
    # Up for the whole window, however slowly a loaded machine paces its
    # frames: a critical banner's ten seconds ran out under xdist.
    notifications.NOTES.until = time.ticks_add(time.ticks_ms(), 600000)
    gc.collect()
    gc.disable()
    info["banner"] = _frames(loop, @WINDOW_MS@, False, @MIN_FRAMES@)
    gc.enable()
    info["banner_up"] = notifications.NOTES.up() is not None
    info["banner_top"] = loop.ws.wm.top_kind()
    scheduler.SCHED.stop(pid)
    notifications.NOTES.reset()


def periodic(loop, info):
    """The console's work that runs on the wall clock, each made due and run
    alone: the battery's read (device/battery.py, every REFRESH_MS) and the
    task manager's accounting (Procs.account, every METER_MS) over a table
    that holds the services stopped above. A window holds one of them or
    none depending on how fast the machine runs its frames."""
    from gc import mem_alloc
    import scheduler
    ws = loop.ws
    b = ws.battery
    pr = ws.procs
    b._at = None
    b.level()
    gc.collect()
    gc.disable()
    out = []
    for _ in range(3):
        b._at = None
        a = mem_alloc()
        b.level()
        out.append(mem_alloc() - a)
    info["battery"] = out
    out = []
    for _ in range(3):
        now = time.ticks_ms()
        pr._acct_t = time.ticks_add(now, -60000)
        a = mem_alloc()
        pr.account(now)
        out.append(mem_alloc() - a)
    info["account"] = out
    gc.enable()
    info["battery_level"] = b.level()
    info["account_rows"] = len(scheduler.SCHED.procs)


def _typing(loop, ms, least=0):
    """Notes' note typed into, one key every fourth frame, handed to its
    editor handle as shell_bench's typing hands it (the edit is the
    document's, outside the frame measured): what each frame allocates,
    over `ms` and at least `least` frames."""
    from gc import mem_alloc
    keys = b"the quick brown fox jumps over the lazy dog "
    fed = loop.ws.run.player.ns["ed"]
    out = []
    n = 0
    t0 = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), t0) < ms or n < least:
        if n % 4 == 0:
            fed.key(keys[(n // 4) % len(keys)])
        n += 1
        a = mem_alloc()
        loop.step()
        out.append(mem_alloc() - a)
    return out


def notes(loop, info):
    """Notes with a note open, idle and typed into: the app cart a desk
    runs every day, on the verbs."""
    ws = loop.ws
    ws.spine.exit()
    for _ in range(30):
        loop.step()
    info["notes_title"] = ws.home.launch_named("Notes")
    for _ in range(30):
        loop.step()
    ns = ws.run.player.ns
    got, err = ns["files"].new_name("probe")
    ws.run.player.tree.act("open_name", got)
    for _ in range(60):
        loop.step()
    info["notes_error"] = str(ws.cart_error)
    info["notes_focused"] = ns["ed"] is not None and ws.run.player.tree.typing()
    _typing(loop, 1500)                  # the first keys' edges, settled
    # ...and the idle save they owe (EditorHandle.AUTOSAVE_MS), an event of
    # its own: idle is what comes after it.
    fed = ns["ed"]
    t0 = time.ticks_ms()
    while fed.dirty() and time.ticks_diff(time.ticks_ms(), t0) < 15000:
        loop.step()
    info["notes_saved"] = not fed.dirty()
    for _ in range(30):
        loop.step()
    gc.collect()
    gc.disable()
    d0 = ws.frame_state.frames_drawn
    info["notes_idle"] = _frames(loop, @WINDOW_MS@, False, @MIN_FRAMES@)
    d1 = ws.frame_state.frames_drawn
    info["notes_text0"] = len(fed.text())
    info["notes_typing"] = _typing(loop, @WINDOW_MS@, @MIN_FRAMES@)
    info["notes_idle_drawn"] = d1 - d0
    info["notes_typing_drawn"] = ws.frame_state.frames_drawn - d1
    info["notes_text"] = len(fed.text())
    gc.enable()
    notes_swiped(loop, info)


def notes_swiped(loop, info):
    """The note swiped up and down its long text: what each frame of the
    drag and of the coast after it allocates, whether it drew and whether it
    shifted."""
    import moy_loop
    from gc import mem_alloc
    ws = loop.ws
    fed = ws.run.player.ns["ed"]
    fed.set_text("\n".join("Line %d of a long note, with words enough to wrap past the "
                           "edge of the paper" % i for i in range(120)))
    fed.save()
    for _ in range(60):
        loop.step()
    x, y, w, h = ws.run.player.tree.engine.view("note")[:4]
    out = []
    for rep in range(4):
        y0, y1 = (y + h * 3 // 4, y + h // 4) if rep % 2 == 0 else (y + h // 4, y + h * 3 // 4)
        moy_loop.swipe(x + w // 2, y0, x + w // 2, y1, 12)
        gc.collect()
        gc.disable()
        for _ in range(40):
            d0 = ws.frame_state.frames_drawn
            m = mem_alloc()
            loop.step()
            if rep:
                out.append((mem_alloc() - m, ws.frame_state.frames_drawn - d0,
                            ws.frame_change == "shift"))
        gc.enable()
    info["notes_swipe"] = out


def code(loop, info, tag="code_c"):
    """The Editor's Code tab, a `ui.text_editor`: typed into (a key every
    fourth frame, the edit the editor's, outside the frame measured), then
    its view sent down the file and back by the wheel, which glides it.
    What each frame allocates, and what the tab's page's paint allocates
    (its text editor's rows and its status line are the engine's)."""
    from gc import mem_alloc
    ws = loop.ws
    ws.spine.exit()
    for _ in range(30):
        loop.step()
    ed = None
    for cart in ws.carts.all:            # a cart whose code the Editor opens
        ws.open_in_editor(cart)
        ws.text.set_menu_view("code")
        ed = ws.editor
        if ed is not None:
            break
        ws.spine.exit()
    info[tag + "_cart"] = cart.get("title")
    # the Code tab's page made again, opened at its next draw
    import uitree_editor
    import code_ui
    import code_layer
    cl = ws.code_layer
    old = cl.page
    cl.page = uitree_editor.page(getattr(code_ui, cl.PAGE), cl._host, code_layer._Damage(ws))
    cl.page.host_arrows = True
    cl.page.pointer_down = old.pointer_down
    cl._opened = False
    ed.set_text("\n".join("value_%d = probe(%d) + 1  # a line of the cart" % (i, i)
                          for i in range(120)))
    ed.row = 5
    ed.col = 0
    for _ in range(60):
        loop.step()
    info[tag + "_top"] = ws.wm.top_kind()
    cl = ws.code_layer
    page = cl.page
    info[tag + "_engine"] = type(page).__name__
    acc = [0, 0]                        # draw bytes, draws
    draw = page.paint

    def _draw(*a, **k):
        m = mem_alloc()
        got = draw(*a, **k)
        acc[0] += mem_alloc() - m
        acc[1] += 1
        return got

    page.paint = _draw
    us = []
    keys = b"score = score + 1  "

    def typing(ms):
        out = []
        n = 0
        t0 = time.ticks_ms()
        # the window's frames, not only its milliseconds: a loaded host
        # (preflight's xdist) fits fewer frames into the same time
        while time.ticks_diff(time.ticks_ms(), t0) < ms or n < @MIN_FRAMES@:
            if n % 4 == 0:
                ed.key(keys[(n // 4) % len(keys)])
                ws.mark_dirty()
            n += 1
            a = mem_alloc()
            t = time.ticks_us()
            loop.step()
            us.append(time.ticks_diff(time.ticks_us(), t))
            out.append(mem_alloc() - a)
        return out

    def take():
        got = list(acc)
        for i in range(len(acc)):
            acc[i] = 0
        return got

    typing(1000)                         # the first keys' edges, settled
    gc.collect()
    gc.disable()
    take()
    del us[:]
    info[tag + "_typing"] = typing(@WINDOW_MS@)
    info[tag + "_typing_acc"] = take()
    us.sort()
    info[tag + "_typing_us"] = us[len(us) // 2] if us else None
    gc.enable()
    for _ in range(30):
        loop.step()
    gc.collect()
    gc.disable()
    take()
    del us[:]
    out = []

    class _Wheel:
        wheel_x = 0
        wheel_y = 0
        mods = 0
    wheel = _Wheel()
    # the wheel reaches the tab as a frame's input does: handed to its host
    # as the frame begins (a wheel set between frames is the next input's to
    # overwrite), so the view glides over the frames after it
    begin = cl._host.begin
    due = [0]

    def _begin(cv, th, rect, desk=False, window=False, elsewhere=False):
        if due[0]:
            wheel.wheel_y = due[0]
            due[0] = 0
            cl._wheel(wheel)
        return begin(cv, th, rect, desk, window, elsewhere)
    cl._host.begin = _begin
    for notches in (2, -2) * 4:
        due[0] = notches                 # the wheel, which glides the view
        ws.mark_dirty()
        for _ in range(40):
            a = mem_alloc()
            t = time.ticks_us()
            loop.step()
            us.append(time.ticks_diff(time.ticks_us(), t))
            out.append(mem_alloc() - a)
    del cl._host.begin
    info[tag + "_glide"] = out
    info[tag + "_glide_acc"] = take()
    gc.enable()
    us.sort()
    info[tag + "_glide_us"] = us[len(us) // 2] if us else None
    del page.paint
    cl.page = old                       # the console's own page again, for the passes after
    cl._opened = False
    ws.spine.exit()
    for _ in range(30):
        loop.step()


class _Resp:
    def __init__(self, data, status=200):
        import io
        self._b = io.BytesIO(data)
        self.status = status
        self.length = len(data)
        self.closed = False

    def readinto(self, buf):
        return self._b.readinto(buf)

    def close(self):
        self.closed = True


class _Net:
    """Get Carts' transport over the staged shelf: {url: file}."""

    def __init__(self, routes):
        self.routes = routes
        self.up = True

    def online(self):
        return True

    def open(self, url):
        f = self.routes.get(url)
        if f is None:
            return _Resp(b"not found", 404)
        with open(f, "rb") as fh:
            return _Resp(fh.read())


APPS = ("appearance", "storybook", "getcarts", "myart")


def apps(loop, info):
    """Each restyled app open, idle, then its content swiped: what each
    frame allocates, and which drag frames shifted."""
    import moy_loop
    from gc import mem_alloc
    ws = loop.ws
    ws.spine.exit()
    for _ in range(30):
        loop.step()
    ws.cart_net = _Net(json.load(open(ROOT + "/net/routes.json")))
    W, H = ws.sys_canvas.w, ws.sys_canvas.h
    for app in APPS:
        a = ws.app(app)
        info[app + "_open"] = ws.spine.open_app(a)
        for _ in range(60):
            loop.step()
        t0 = time.ticks_ms()
        while time.ticks_diff(time.ticks_ms(), t0) < 20000:
            now = time.ticks_ms()
            if not ((ws.toast_until and time.ticks_diff(ws.toast_until, now) > 0)
                    or getattr(a, "phase", "list") != "list"
                    or getattr(a, "_covers", None)):
                break
            loop.step()
        for _ in range(30):
            loop.step()
        info[app + "_top"] = ws.wm.top_kind()
        gc.collect()
        gc.disable()
        idle = []
        for _ in range(60):
            m = mem_alloc()
            loop.step()
            idle.append(mem_alloc() - m)
        info[app + "_idle"] = idle
        gc.enable()
        for y0, y1 in ((H * 3 // 4, H // 4), (H // 4, H * 3 // 4)):
            moy_loop.swipe(W // 2, y0, W // 2, y1, 25)     # every picture met once
            for _ in range(30):
                loop.step()
        # ...and made: My Art makes a picture a quiet frame, and a loaded
        # machine's longer frames carry a swipe past more of them
        for _ in range(600):
            if not getattr(a, "idle_owed", False):
                break
            loop.step()
        drag = []
        for rep in range(3):
            y0, y1 = (H * 3 // 4, H // 4) if rep % 2 == 0 else (H // 4, H * 3 // 4)
            moy_loop.swipe(W // 2, y0, W // 2, y1, 25)
            gc.collect()
            gc.disable()
            for _ in range(30):
                d0 = ws.frame_state.frames_drawn
                m = mem_alloc()
                loop.step()
                drag.append((mem_alloc() - m, ws.frame_state.frames_drawn - d0,
                             ws.frame_change == "shift"))
            gc.enable()
        info[app + "_drag"] = drag
        ws.spine.exit()
        for _ in range(30):
            loop.step()


def editor(loop, info):
    """The Editor's table of parts (docs/history/ui_api_2026-10.md section 2):
    the Blocks outline grown to 40 rows, its cursor walked a row a frame
    (the move handed in between frames, as a key's edit is) and its rows
    swiped and coasting: what each frame and the page's draw allocate."""
    import moy_loop
    from gc import mem_alloc
    ws = loop.ws
    W, H = ws.sys_canvas.w, ws.sys_canvas.h
    banner = ws.toast_until
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Star Catcher"))
    for tab in ("blocks",):
        ws.text.set_menu_view(tab)
        bu = ws.block_ui
        be = bu.blocks_ed
        while len(be.rows) < 40:
            be.rows.append(be.rows[-1])
        be._hist.gen += 1
        be.cur = 0
        move = bu._blk_move_cursor
        ws.mark_dirty()
        for _ in range(60):
            loop.step()
        info[tab + "_view"] = ws.menu_view
        # the page's own draw, measured apart from the Editor's frame around it
        import block_editor_ui
        page = block_editor_ui.BlockEditorUI
        drew = [0]
        draw = page._draw_blocks

        def counted(self, dt=0):
            m0 = mem_alloc()
            draw(self, dt)
            drew[0] += mem_alloc() - m0
        page._draw_blocks = counted
        gc.collect()
        gc.disable()
        walk = []
        for d in (1,) * 24 + (-1,) * 24:
            move(d)
            ws.mark_dirty()
            d0 = ws.frame_state.frames_drawn
            m = mem_alloc()
            loop.step()
            walk.append((mem_alloc() - m, ws.frame_state.frames_drawn - d0))
        gc.enable()
        info[tab + "_walk"] = walk
        info[tab + "_page"] = drew[0]
        drag = []
        for rep in range(2):
            y0, y1 = (H * 3 // 4, H // 3) if rep % 2 == 0 else (H // 3, H * 3 // 4)
            moy_loop.swipe(W // 4, y0, W // 4, y1, 25)
            gc.collect()
            gc.disable()
            for _ in range(30):
                d0 = ws.frame_state.frames_drawn
                p0 = drew[0]
                loop.step()
                drag.append((drew[0] - p0, ws.frame_state.frames_drawn - d0,
                             ws.frame_change == "shift"))
            gc.enable()
        page._draw_blocks = draw
        info[tab + "_drag"] = drag
        info[tab + "_banner"] = ws.toast_until != banner
    ws.spine.exit()
    for _ in range(30):
        loop.step()


def status_page(loop, info):
    """A Python item's section that is a page (Music's compact card,
    music_card) in its slot of the handheld's control center, redrawn every
    frame: what each frame allocates, its first frame and then eight more."""
    from gc import mem_alloc
    from status_items import ITEMS
    import music_app as M
    ws = loop.ws
    st = M.STREAM
    st.card = M.card_of({"state": "playing", "title": "Boards of Canada - Dayvan Cowboy",
                         "volume": 60}, ("radio", "Groove Salad", "http://x/"))
    it = ITEMS.add(78, "music", M.MusicSection(st), 0)
    it.show()
    ws.toggle_popover("control")
    for _ in range(10):
        loop.step()
    drawn = []
    gc.collect()
    gc.disable()
    for k in range(9):
        ws.popover_touch()
        m = mem_alloc()
        loop.step()
        drawn.append(mem_alloc() - m)
    gc.enable()
    info["status_page_slot"] = ws.sysmenu.open and ws.sysmenu.comp.secs[0] is not None
    ws.close_popover()
    it.remove()
    st.card = None
    info["status_page"] = drawn
    ws.mark_dirty()
    for _ in range(10):
        loop.step()


def status_panel(loop, info):
    """A compiled program's status item's panel (status_items.Panel: a
    text row, a button, a toggle and a slider), listed in the handheld's
    control center (`cc_ui`'s page), redrawn every frame: what each frame
    allocates, its first frame and then eight more."""
    from gc import mem_alloc
    from status_items import ITEMS, parse
    ws = loop.ws
    h = ITEMS.show_compiled(77, "music", 0, 0)
    it = ITEMS.slots[h - 1]
    it.section.set(parse("text Now playing\tGroove Salad\nbutton skip Skip\n"
                         "toggle shuffle Shuffle 1\nslider vol Volume 0 10 6"))
    it.changed()
    ws.toggle_popover("control")
    for _ in range(10):
        loop.step()
    drawn = []
    gc.collect()
    gc.disable()
    for k in range(9):
        ws.popover_touch()
        m = mem_alloc()
        loop.step()
        drawn.append(mem_alloc() - m)
    gc.enable()
    info["status_panel_kind"] = type(ws.sysmenu.comp).__name__ if ws.sysmenu.open else None
    ws.close_popover()
    it.remove()
    info["status_panel"] = drawn
    ws.mark_dirty()
    for _ in range(10):
        loop.step()


def _pop_seen(ws, widget):
    """What the open popover shows that a step moves: the clock's month,
    the control center's Volume."""
    if widget == "clock":
        return ws.sysmenu.comp.month()
    return ws.settings_layer.level("volume")[0]


def popovers(loop, info):
    """The bar's popovers a handheld opens (runtime/system/popover.py): the
    clock's month and the control center, each open and idle, then stepped
    every fourth frame as its key steps it (the month paged, the Volume
    lowered, handed to the popover as its handler does, the key's decoding
    outside the frame measured): what each frame allocates. The open
    frame's cost is recorded beside them, unpinned (an open is an event)."""
    from gc import mem_alloc
    ws = loop.ws
    sl = ws.settings_layer
    for widget in ("clock", "control"):
        for _ in range(30):
            loop.step()
        gc.collect()
        gc.disable()
        m = mem_alloc()
        ws.toggle_popover(widget)
        loop.step()
        info["pop_%s_open" % widget] = mem_alloc() - m
        gc.enable()
        info["pop_%s_kind" % widget] = type(ws.sysmenu.comp).__name__ if ws.sysmenu.open else None
        for _ in range(30):
            loop.step()
        gc.collect()
        gc.disable()
        idle = []
        for _ in range(60):
            m = mem_alloc()
            loop.step()
            idle.append(mem_alloc() - m)
        info["pop_%s_idle" % widget] = idle
        before = _pop_seen(ws, widget)
        step = []
        for n in range(60):
            if n % 4 == 0:
                if widget == "clock":
                    ws.sysmenu.comp.page(1 if n % 8 == 0 else -1)
                else:
                    cur, lo, _hi = sl.level("volume")
                    sl.set_level("volume", cur - 1 if cur > lo + 1 else cur + 1)
                    ws.mark_dirty()
                ws.popover_touch()
            m = mem_alloc()
            loop.step()
            step.append(mem_alloc() - m)
        info["pop_%s_stepped" % widget] = step
        info["pop_%s_moved" % widget] = _pop_seen(ws, widget) != before
        gc.enable()
        ws.close_popover()
        for _ in range(30):
            loop.step()

def achievements(loop, info):
    """Settings' Achievements page, idle at its top, then swiped to its end
    and idle there: what each idle frame allocates. The page shows three
    badges set for it, and the run's own go back after: a badge the run had
    earned and the page's set lacks would be earned again by the next
    scenario's open, its banner over the frames that scenario measures."""
    import moy_loop
    from gc import mem_alloc
    ws = loop.ws
    earned = ws.ach.rows().get(ws.ach.key, None)
    ws.ach.seed({"first_open": 20261012, "first_run": 0, "konami": 0})
    ws.open_settings()
    # the rows page swiped, its pictures met once: what each frame of a drag
    # and its coast allocates, and which shifted
    W, H = ws.sys_canvas.w, ws.sys_canvas.h
    for _ in range(60):
        loop.step()
    # the rows page idle: what each frame allocates, and the handlers its engine ran
    rows = ws.settings_layer.rows
    calls = sum(rows.engine.frame_calls) + rows.engine.calls
    gc.collect()
    gc.disable()
    idle = []
    reads = []
    for _ in range(60):
        at = rows._read_at
        m = mem_alloc()
        loop.step()
        idle.append(mem_alloc() - m)
        reads.append(rows._read_at != at)
    gc.enable()
    info["settings_idle"] = idle
    info["settings_idle_reads"] = reads
    info["settings_idle_calls"] = sum(rows.engine.frame_calls) + rows.engine.calls - calls
    drag = []
    for rep in range(4):
        y0, y1 = (H * 3 // 4, H // 4) if rep % 2 == 0 else (H // 4, H * 3 // 4)
        moy_loop.swipe(W // 2, y0, W // 2, y1, 25)
        gc.collect()
        gc.disable()
        for _ in range(30):
            d0 = ws.frame_state.frames_drawn
            m = mem_alloc()
            loop.step()
            if rep:
                drag.append((mem_alloc() - m, ws.frame_state.frames_drawn - d0,
                             ws.frame_change == "shift"))
        gc.enable()
    info["settings_drag"] = drag
    ws.settings_layer.open_page("achievements")
    for _ in range(60):
        loop.step()
    info["ach_page"] = ws.settings_layer.page
    for key in ("ach_idle", "ach_scrolled"):
        for _ in range(30):
            loop.step()
        for _ in range(300):              # the swipe's coast comes to rest
            if not ws.settings_layer._input_host().moving:
                break
            loop.step()
        gc.collect()
        gc.disable()
        idle = []
        for _ in range(60):
            m = mem_alloc()
            loop.step()
            idle.append(mem_alloc() - m)
        info[key] = idle
        gc.enable()
        moy_loop.swipe(W // 2, H * 3 // 4, W // 2, H // 4, 25)
    ws.exit_settings()
    ws.ach.rows().set(ws.ach.key, earned if earned is not None else {})
    for _ in range(30):
        loop.step()


def home(loop, info):
    """The home with nothing pressed: what each frame paints and allocates."""
    ws = loop.ws
    for _ in range(60):
        loop.step()
    info["home_top"] = ws.wm.top_kind()
    gc.collect()
    gc.disable()
    d0 = ws.frame_state.frames_drawn
    info["home_idle"] = _frames(loop, @WINDOW_MS@, False, @MIN_FRAMES@)
    info["home_idle_drawn"] = ws.frame_state.frames_drawn - d0
    gc.enable()
    # A card right, then back, BAND_STEPS frames each (the home's right and
    # left keys, held a frame): the carousel glides, its moving frames the
    # band's (its page's pass over its ground), then rests. A frame's
    # allocation and whether it drew.
    src = ws.input.source("kbd")
    gc.collect()
    gc.disable()
    d0 = ws.frame_state.frames_drawn
    band = []
    drew = []
    for k in range(@BAND_MOVES@):
        key = "right" if k % 2 == 0 else "left"
        src.set_button(key, True)
        for j in range(@BAND_STEPS@):
            if j == 1:
                src.set_button(key, False)
            n = ws.frame_state.frames_drawn
            a = gc.mem_alloc()
            loop.step()
            band.append(gc.mem_alloc() - a)
            drew.append(ws.frame_state.frames_drawn != n)
    info["home_band"] = band
    info["home_band_drew"] = drew
    info["home_band_drawn"] = ws.frame_state.frames_drawn - d0
    gc.enable()
    for _ in range(60):
        loop.step()
    home_swiped(loop, info)
    home_live(loop, info)


def home_live(loop, info):
    """The home over a LIVE wallpaper (Sakura, a cart with `_update`): every
    frame is the home's full paint, the wallpaper's frame and its blit
    included, and allocates nothing beyond what the wallpaper cart's own
    code makes. Then the carousel dragged across it, the wallpaper held
    still (`Wallpaper.held`): each frame and whether it advanced."""
    ws = loop.ws
    was = ws.look.wallpaper_id
    ws.look.select_wallpaper("moybyte.sakura", persist=False)
    for _ in range(60):
        loop.step()
    # The wallpaper guard's heal (its strike forgiven after HEAL_FRAMES) is a
    # settings write behind by up to a second: an event, landed before the window.
    ws.prefs.write_now()
    w = ws.wallpaper
    info["home_live_anim"] = w.is_animating(FRAME_S)
    gc.collect()
    gc.disable()
    d0 = ws.frame_state.frames_drawn
    info["home_live"] = _frames(loop, @WINDOW_MS@, False, @MIN_FRAMES@)
    info["home_live_drawn"] = ws.frame_state.frames_drawn - d0
    gc.enable()
    g, (bx, by, bw, bh) = ws.launcher, ws.launcher.band_rect()
    cy = by + bh // 2
    held = [0]          # (a count, not a list a frame grows: the frames measure it)
    real = w.held

    def _held():
        r = real()
        if r:
            held[0] += 1
        return r
    w.held = _held
    info["home_live_drag"] = _swiped(loop, bx + bw * 3 // 4, cy, bx + bw // 4, cy, 12, 40)
    w.held = real
    info["home_live_held"] = held[0]
    ws.look.select_wallpaper(was, persist=False)
    for _ in range(60):
        loop.step()


def _swiped(loop, x0, y0, x1, y1, n, steps):
    """A finger swiped from (x0, y0) to (x1, y1) over `n` frames and let
    go, and `steps` frames from its press: each frame's allocation, and
    whether it drew."""
    import moy_loop
    from gc import mem_alloc
    ws = loop.ws
    out = []
    gc.collect()
    gc.disable()
    moy_loop.swipe(x0, y0, x1, y1, n)
    for _ in range(steps):
        d0 = ws.frame_state.frames_drawn
        m = mem_alloc()
        loop.step()
        out.append((mem_alloc() - m, ws.frame_state.frames_drawn != d0))
    gc.enable()
    return out


def home_swiped(loop, info):
    """The home's bands under a finger: the carousel flung across over
    cards it meets for the first time, and again from its start, then
    the icons arrangement dragged up its rows and flung, on the Games tab
    (the shelf, `_stage_shelf`), and the carousel and the tab put back.
    What each frame allocates and whether it drew."""
    ws = loop.ws
    tab = ws.launcher.tab
    ws.home.set_home_tab("games")

    def _top():
        g = ws.launcher
        g.sel = 0
        g.scroll = 0
        ws.mark_dirty()
        for _ in range(60):
            loop.step()
        return g, g.band_rect()

    g, (bx, by, bw, bh) = _top()
    cy = by + bh // 2
    info["home_fling"] = _swiped(loop, bx + bw * 3 // 4, cy, bx + bw // 4, cy, 5,
                                 @FLING_STEPS@)
    g, (bx, by, bw, bh) = _top()
    info["home_fling_again"] = _swiped(loop, bx + bw * 3 // 4, cy, bx + bw // 4, cy, 5,
                                       @FLING_STEPS@)
    ws.home.set_home_arrangement("icons")
    g, (bx, by, bw, bh) = _top()
    c = g._cells()
    info["icons_rows"] = (len(g.items), c.rows * c.cols)
    cx = bx + bw // 2
    info["icons_drag"] = _swiped(loop, cx, by + bh - 10, cx, by + 10, 40, 70)
    _top()
    info["icons_fling"] = _swiped(loop, cx, by + bh * 3 // 4, cx, by + bh // 4, 5,
                                  @FLING_STEPS@)
    ws.home.set_home_arrangement("carousel")
    ws.home.set_home_tab(tab)
    _top()


# The console's clock as the measurement drives it: one slot of the T-Deck's
# 60 fps cap a frame, whatever the frame cost. A glide, a fling and a swipe's
# release velocity then run the same frames on any machine: on the loop's own
# clock a loaded machine's longer frames run them in fewer frames and a fast
# machine's in more.
FRAME_S = 1 / 60


class _HeldClock:
    """The bar's wall clock, held at the minute the run began. A minute
    turning re-sets the bar's text on the next frame that draws it (about
    1.6 KB), at a moment of the wall clock, which the frames measured do not
    run on: a home band frame it fell on read over HOME_BAND_FRAME."""

    def __init__(self):
        self.lt = time.localtime()

    def localtime(self, t=None):
        return self.lt


class _Loop:
    """The kernel's loop as the measurement drives it: one step a frame over
    the console the board's run_desktop handed it, the console's frame
    handed FRAME_S as its dt, the bar's clock held (_HeldClock)."""

    def __init__(self, desktop):
        import moy_loop
        import bar_layer
        ws = self.ws = desktop.ws
        self.step = moy_loop.step
        frame = ws.frame

        def _frame(dt):
            frame(FRAME_S)
        ws.frame = _frame
        bar_layer._wc = _HeldClock()
        ws.bar_layer.clock_at = -1      # read the held clock from the next frame


def main():
    try:
        import fake_machine
        sys.modules["machine"] = fake_machine
        import moycore as _real_moycore
        import moycore_shim
        moycore_shim.install(_real_moycore, moycore_shim)
        sys.modules["moycore"] = moycore_shim

        import moybyte_sd
        moybyte_sd._live_mounted = True      # the card attached at boot
        import device_boot
        import moy_runtime

        def _load(self, boot, store):
            carts, root = boot.load_carts(store, [], root=ROOT + "/carts",
                                          media="SD")
            # The card's built-ins were staged by hand, not written by a
            # seed: record them as the seed's roster, which is how a board's
            # store knows its built-ins (moy_store_base.seeded).
            import os
            import moy_store_base
            moy_store_base.seeded(root, [n for n in os.listdir(root)
                                         if moy_store_base.builtin_ns(n)])
            self.on_sd = True                # the T-Deck's store is its card
            return carts, root, None

        moy_runtime.BusStore.load = _load
        import desktop_spine
        desktop_spine.POWER_SAVE_MS = 0
        if @DESK@:
            # the windowed tier on the desk-sized panel (_stage's `desk`)
            from wm_windowed import WindowedWM
            build = moy_runtime.build_desktop

            def _windowed(*a, **k):
                k["wm"] = WindowedWM
                k["game_wh"] = (320, 240)
                return build(*a, **k)

            moy_runtime.build_desktop = _windowed
        @ENTRY@(_Loop(moy_runtime.run_desktop()))
    except BaseException as exc:             # noqa -- say it, then end the run
        sys.print_exception(exc)
    DONE.release()

@MORE@


# The console's imports nest deeper than the desktop port's main-thread C stack
# allows; a board's task has the room, and so does a thread given it.
_thread.stack_size(4 << 20)
_thread.start_new_thread(main, ())
DONE.acquire()
time.sleep_ms(50)
'''

MANIFEST = {"format": "moy-1", "title": "Frame Probe", "runtime": "wasm",
            "main": "main.wasm", "memory": 16, "fps": "free",
            "input": ["buttons", "touch", "keyboard"]}

# Each measured window, in ms: two PERF periods (2 s) and a T-Deck diag tick
# (3 s) fall inside it.
WINDOW_MS = 4500

# ...and the frames each takes in at least, whatever the machine's load. A
# window's power is its frame count -- an allocation on one frame in eight
# nets 16 bytes x frames / 8 against SLACK -- and a loaded machine (xdist
# beside the rest of the suite) fits a third of the frames into the same
# milliseconds, so it runs its windows longer instead: about what the loop
# paces into WINDOW_MS on a machine to itself, as CI's serial run has it.
MIN_FRAMES = 150

# The home band's moves, the frames each is given, and the frames at the end
# of each that are still: the slide (MOY_UI_SLIDE_MS, 200 ms) draws 13 frames
# at the driver's FRAME_S and the selection settles on the third after it,
# so a move is still from its 17th frame.
BAND_MOVES = 6
BAND_STEPS = 40
BAND_REST = 16
# The frames a fling's run is measured over, from its press: the swipe's
# five, the coast, the glide home and a rest.
FLING_STEPS = 150


def _stage(dest, exe, apps=False, desk=False):
    """The T-Deck's image as a board stages it, frozen, and the fakes under
    it. `desk`: the windowed tier's modules too (the Waveshare P4's from
    runtime/, which the T-Deck denies) and a desk-sized panel."""
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import board_config
    finally:
        sys.path.pop(0)
    stage = dest / "stage"
    stage.mkdir()
    mods = board_config.staged_modules(TDECK, root=ROOT)
    if desk:
        runtime = ROOT / "runtime"
        for name, src in board_config.staged_modules(P4, root=ROOT).items():
            if name not in mods and runtime in Path(src).resolve().parents:
                mods[name] = src
    for name, src in mods.items():
        shutil.copyfile(src, stage / name)
    for name, src in board_config.staged_packages(TDECK, root=ROOT).items():
        shutil.copytree(src, stage / name,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for name in ("moy_runtime.py", "tdeck_input.py"):
        shutil.copyfile(TDECK / "modules" / name, stage / name)
    (stage / "carts_data.py").write_text("CARTS_Z = []\n")
    (stage / board_config.BOARD_VALUES).write_text(board_config.board_values_module(TDECK))
    # FROZEN, as on a board: compiled ahead by the tree's own mpy-cross. A
    # desktop MicroPython compiling a hundred modules at import nests past its
    # C-stack limit, and no board ever compiles them at all.
    mpy_cross = Path(exe).resolve().parents[3] / "mpy-cross" / "build" / "mpy-cross"
    for src in sorted(stage.rglob("*.py")):
        subprocess.run([str(mpy_cross), "-o", str(src.with_suffix(".mpy")),
                        "-s", src.name, str(src)], check=True,
                       capture_output=True, cwd=str(src.parent))
        src.unlink()
    fakes = dest / "fakes"
    fakes.mkdir()
    for name, body in FAKES.items():
        if desk and name == "moy_lcd.py":
            body = body.replace("WIDTH = 320", "WIDTH = %d" % DESK_W).replace(
                "HEIGHT = 240", "HEIGHT = %d" % DESK_H)
        (fakes / name).write_text(body.lstrip("\n").replace("@FORMAT@", format_version()))
    cart = dest / "carts" / "frame_probe.moy"
    cart.mkdir(parents=True)
    (cart / "manifest.json").write_text(json.dumps(MANIFEST))
    # The module head up to its memory section (1 page), and a placeholder for
    # this chip's compiled module: the shim's engine never reads either. Named
    # for the shim's FORMAT too (moy_wasm.py above), or moycore_glue finds no
    # module by that name and this test measures the interpreter fallback
    # instead of the AOT path it means to.
    (cart / "main.wasm").write_bytes(b"\0asm\1\0\0\0\5\3\1\0\x10")
    (cart / ("main.xtensa.f%s.aot" % format_version())).write_bytes(b"AOT")
    (cart / "config.json").write_text("{}")
    shutil.copytree(ROOT / "system_carts" / "moybyte.notes.moy",
                    dest / "carts" / "moybyte.notes.moy")
    shutil.copytree(ROOT / "system_carts" / "moybyte.star_catcher.moy",
                    dest / "carts" / "moybyte.star_catcher.moy")
    shutil.copytree(ROOT / "system_carts" / "moybyte.sakura.moy",
                    dest / "carts" / "moybyte.sakura.moy")
    if apps:
        _stage_shelf(dest)
        for app in ("appearance", "storybook", "get_carts", "my_art"):
            shutil.copytree(ROOT / "system_carts" / ("moybyte.%s.moy" % app),
                            dest / "carts" / ("moybyte.%s.moy" % app))
        _stage_app_data(dest)


def _stage_shelf(dest):
    """Games enough for the home's bands to scroll (the icons' rows past
    the glass): SHELF_GAMES of the kid's own, copies of Star Catcher under
    their own names with no cover, so each card is its title tile and no
    cover decodes inside a measured window."""
    src = ROOT / "system_carts" / "moybyte.star_catcher.moy"
    for i in range(SHELF_GAMES):
        d = dest / "carts" / ("mine.game%02d.moy" % i)
        shutil.copytree(src, d, ignore=shutil.ignore_patterns("cover.png"))
        m = json.loads((d / "manifest.json").read_text())
        m["title"] = "Game %02d" % i
        m["id"] = "mine.game%02d" % i
        m["moybyte"].pop("system", None)
        m["moybyte"].pop("order", None)
        (d / "manifest.json").write_text(json.dumps(m))


SHELF_GAMES = 24


def _stage_app_data(dest):
    """What the apps show: a shelf of twelve carts with covers for Get Carts
    (an index and its covers, served from files), eight stories, fourteen
    drawings."""
    from runtime import moy_carts
    from runtime import story_doc as D
    from cart_store_fixtures import INDEX_URL, snapshot
    root = str(dest / "carts")
    net = dest / "net"
    net.mkdir()
    index = json.loads(snapshot("index.json"))
    base = INDEX_URL.rsplit("/", 1)[0] + "/"
    pngs = sorted((ROOT / "system_carts").glob("*/cover.png"))
    routes = {}
    shelf = []
    for i in range(12):
        c = dict(index["carts"][i % len(index["carts"])])
        c["id"] = "c%02d" % i
        c["name"] = "Cart %02d" % i
        c["folder"] = "c%02d.moy" % i
        png = pngs[i % len(pngs)].read_bytes()
        w, h = struct.unpack(">II", png[16:24])
        url = "carts/c%02d/cover.png" % i
        c["cover"] = {"url": url, "size": len(png), "w": w, "h": h,
                      "sha256": hashlib.sha256(png).hexdigest()}
        (net / ("%d.png" % i)).write_bytes(png)
        routes[base + url] = str(net / ("%d.png" % i))
        shelf.append(c)
    index["carts"] = shelf
    (net / "index.json").write_text(json.dumps(index))
    routes[INDEX_URL] = str(net / "index.json")
    (net / "routes.json").write_text(json.dumps(routes))
    for i in range(8):
        doc = D.new_doc("Story %d" % i)
        moy_carts.save_file("stories", "story%d/story.json" % i, D.write(doc), root)
    for i in range(14):
        w, h = 320, 240
        px = bytearray([1 + i % 15]) * (w * h)
        for y in range(h // 4, h * 3 // 4):
            px[y * w + w // 4:y * w + w * 3 // 4] = bytes([(i * 3) % 16]) * (w // 2)
        moy_carts.save_file("drawings", "art%02d" % i,
                            moy_carts.encode_moyimg(w, h, bytes(px)), root)


def _run(tmp_path, entry="measure", more="", why=None, stage=None, desk=False):
    """Boot the T-Deck's console on the boards' model and hand its loop to
    the driver's `entry`: `measure` by default, or a function `more` (driver
    source) defines. `stage(dest)` adds to the staged card before the boot;
    `desk`: the windowed tier on a desk-sized panel instead (DESK_W x
    DESK_H, the Waveshare P4's). Returns the RESULT line's dict and the
    run's output."""
    exe = require_unix_mp(
        "moycore", "moy_gfx", "moy_audio", board_model=True,
        why=why or (
            "This is the only check that a play frame allocates nothing on "
            "the boards' Python heap. A board pays for garbage in whole-heap "
            "collections that stop the frame and starve a compiled cart's "
            "sound; nothing else in the suite measures a frame's allocation."))
    _stage(tmp_path, exe, apps=True, desk=desk)
    if stage is not None:
        stage(tmp_path)
    script = tmp_path / "driver.py"
    script.write_text(DRIVER.replace("@ROOT@", repr(str(tmp_path)))
                      .replace("@WINDOW_MS@", str(WINDOW_MS))
                      .replace("@MIN_FRAMES@", str(MIN_FRAMES))
                      .replace("@BAND_MOVES@", str(BAND_MOVES))
                      .replace("@BAND_STEPS@", str(BAND_STEPS))
                      .replace("@FLING_STEPS@", str(FLING_STEPS))
                      .replace("@DESK@", repr(bool(desk)))
                      .replace("@ENTRY@", entry).replace("@MORE@", more))
    out_path = tmp_path / "out.txt"
    # stdin stays OPEN and silent, as a board's serial does between commands:
    # the dev channel polls it every frame.
    with open(out_path, "w") as out:
        proc = subprocess.Popen([exe, "-X", "heapsize=64M", str(script)],
                                stdin=subprocess.PIPE, stdout=out,
                                stderr=subprocess.STDOUT)
        try:
            # a hang's guard: the run is its frames, about two minutes on a
            # machine to itself and twice that beside a full load
            proc.wait(timeout=600)
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.stdin.close()
    text = out_path.read_text()
    for line in text.splitlines():
        if line.startswith("RESULT "):
            return json.loads(line[7:]), text
    raise AssertionError("the driver reported nothing:\n" + text[-4000:])


@pytest.fixture(scope="module")
def result(tmp_path_factory, once):
    return once("frame_alloc", lambda: _run(tmp_path_factory.mktemp("frame_alloc")))


# What a window may net, in bytes. Not zero: the input poller is a thread, and
# a call of its that spills its frame to the heap can straddle two readings --
# the block lands in one window and its free in the next. Garbage is what never
# comes back, and a per-frame allocation of even one block nets 16 bytes a
# frame, hundreds of frames a window.
SLACK = 256


def _assert_quiet(deltas, what, text, minute=False):
    """`minute`: a surface under the bar may pay one frame for the clock's
    minute turning inside the window (its text re-set, about 1.5 KB)."""
    assert len(deltas) > 20, "%s: only %d frames measured" % (what, len(deltas))
    spent = [d for d in deltas if d]
    if minute and spent:
        deltas = list(deltas)
        deltas.remove(max(deltas))
    assert sum(deltas) < SLACK, (
        "%s: %d bytes over %d frames; the frames that moved: %s\n%s"
        % (what, sum(deltas), len(deltas), spent[:40], text[-3000:]))


def test_the_compiled_cart_is_the_run_being_measured(result):
    info, text = result
    assert info["title"] == "Frame Probe", text[-3000:]
    assert info["diag"] is False, "not kid mode: PERF DIAG is on"
    assert info["error"] == "None" and info["top"] == "desktop", text[-3000:]
    # The T-Deck shows a compiled cart's frame from the cart's memory, so the
    # hand-off (CartFrame -> present_frame -> the fold) is on the path.
    assert info["frame"] is True, text[-3000:]


def test_a_play_frame_allocates_nothing(result):
    info, text = result
    _assert_quiet(info["idle"], "nothing held", text)


def test_a_play_frame_with_a_button_held_allocates_nothing(result):
    info, text = result
    _assert_quiet(info["held"], "'up' held", text)


def test_a_play_frame_with_a_background_service_allocates_nothing(result):
    info, text = result
    assert info["bg_ran"] > len(info["bg"]) // 2, text[-3000:]
    _assert_quiet(info["bg"], "a background service", text)


def test_a_play_frame_beside_an_asleep_asyncio_service_allocates_nothing(result):
    info, text = result
    assert info["aio_ran"] == "background", text[-3000:]
    _assert_quiet(info["aio"], "an asyncio service asleep", text)


def test_a_play_frame_with_music_playing_allocates_nothing(result):
    info, text = result
    assert info["music_item"] and info["music_polls"] > 2, text[-3000:]
    _assert_quiet(info["music"], "music playing on", text)


def test_a_play_frame_with_ssh_and_the_browser_console_on_allocates_nothing(result):
    info, text = result
    assert info["net_item"] and info["net_gone"], text[-3000:]
    _assert_quiet(info["net"], "SSH and the browser console on", text)


def test_a_play_frame_under_a_notification_banner_allocates_nothing(result):
    info, text = result
    assert info["banner_posted"] and info["banner_up"], text[-3000:]
    assert info["banner_top"] == "desktop", text[-3000:]
    _assert_quiet(info["banner"], "a notification's banner", text)


def test_notes_is_the_run_being_measured(result):
    info, text = result
    assert info["notes_title"] == "Notes", text[-3000:]
    assert info["notes_error"] == "None", text[-3000:]
    assert info["notes_focused"] is True, text[-3000:]
    assert info["notes_saved"] is True, "the idle save never came"
    # The typing window typed, and every key it fed reached the note. The
    # window is wall-clock, so how many keys fit depends on the machine.
    keys = (len(info["notes_typing"]) + 3) // 4
    assert keys >= 4, keys
    assert info["notes_text"] - info["notes_text0"] == keys, (
        info["notes_text0"], info["notes_text"], keys)


def test_notes_idle_paints_nothing_and_a_key_paints_its_frame(result):
    """An app on the verbs is drawn on change (AppFace.animates): idle, not a
    frame; typed into, the frame each key lands in."""
    info, text = result
    assert info["notes_idle_drawn"] == 0, info["notes_idle_drawn"]
    keys = (len(info["notes_typing"]) + 3) // 4
    assert keys - 1 <= info["notes_typing_drawn"] <= keys + 1, (
        info["notes_typing_drawn"], keys)


def test_the_console_s_clocked_work_allocates_nothing(result):
    """The battery's read and the task manager's accounting run on the wall
    clock, so whether a window takes one in depends on the machine's speed:
    under xdist's load a window of MIN_FRAMES spans several. Each is pinned
    here on its own, made due."""
    info, text = result
    assert info["battery_level"] == 55, info["battery_level"]   # 3.8 V resting
    assert info["account_rows"] > 0, "no service row to account"
    assert info["battery"] == [0, 0, 0], info["battery"]
    assert info["account"] == [0, 0, 0], info["account"]


def test_notes_idle_allocates_nothing(result):
    info, text = result
    _assert_quiet(info["notes_idle"], "Notes idle, a note open", text, minute=True)


def test_notes_typing_allocates_nothing(result):
    info, text = result
    _assert_quiet(info["notes_typing"], "Notes typed into", text, minute=True)


def test_a_notes_swipe_shifts_and_allocates_only_the_fingers_answers(result):
    """Notes' note swiped and coasting (its `ui.text_view`): its frames
    shift, and a frame of the drag or the coast allocates no more than the
    finger's answers (the cart's `touch()`), but for each swipe's press,
    whose tap reads the line under the finger (`EditorHandle.tap`)."""
    info, text = result
    swipe = info["notes_swipe"]
    drawn = [d for d in swipe if d[1]]
    shifted = [d for d in drawn if d[2]]
    assert len(drawn) > 30 and len(shifted) > len(drawn) // 2, (len(shifted), len(drawn))
    over = [d for d in drawn if d[0] > ANSWER * 4]
    assert len(over) <= 3, over[:10]           # the three swipes measured: a press each
    assert all(d[0] <= ANSWER * 8 for d in over), over


def _code_tab_bill(info, tag, engine):
    """What the Code tab's frames allocated on one engine, typed into and
    gliding: each line of the bill a failure."""
    bad = []
    assert info[tag + "_top"] == "menu", info[tag + "_top"]
    assert info[tag + "_engine"] == engine, (tag, info[tag + "_engine"])
    for what in ("typing", "glide"):
        drew, draws = info["%s_%s_acc" % (tag, what)]
        print("%s %s: draws %d B over %d, frame %s us, window %d B"
              % (engine, what, drew, draws, info["%s_%s_us" % (tag, what)], sum(info["%s_%s" % (tag, what)])))
        if draws <= 20:
            bad.append("%s, Code %s: %d draws" % (engine, what, draws))
        if drew:
            bad.append("%s, Code %s: its draws allocated %d bytes over %d" % (engine, what, drew, draws))
    return bad


def test_the_code_tabs_text_view_allocates_nothing_typed_or_gliding_on_the_c_engine(result):
    """The Code tab's page draws its text editor on every painted frame:
    its paint allocates nothing, typed into or gliding (the engine draws
    the rows and writes the status line's fields from the document). (A
    frame of the Editor also pays its bar's strip, which every tab draws.)"""
    info, text = result
    bad = _code_tab_bill(info, "code_c", "CEditorPage")
    assert not bad, bad


# -- the desk Editor's Code pane -----------------------------------------------
#
# Not a play frame, but the same bill: on the Waveshare P4 a drag in the desk
# Code pane allocated ~136 KB EVERY frame, so how often the collector came
# depended on the heap's layout (1 collection on one image, 8 on another,
# for the same code). The bytes were a whole Code layout rebuilt per frame:
# the pane's cached layout said "no symbol keys" while the last input, a
# touch, asked for them, so the tab re-laid itself out as it drew and the
# pane put its stale layout back after. What allocated is pinned here by the
# work it did, on the host: the board-model MicroPython above boots a
# handheld, which has no panes.

def test_a_desk_code_drag_frame_does_not_rebuild_the_code_layout(tmp_path):
    sys.path.insert(0, str(ROOT))
    from runtime import host_app, ui_draw
    dt = 1 / 30
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True)
    ws.home.open_desk()
    drv = host_app.ConsoleDriver(ws)
    for _ in range(3):
        drv.frame(dt)
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Star Catcher"))
    ws.editor_app.set_tab("code")
    for _ in range(4):
        drv.frame(dt)
    rebuilt = []
    real = ws.relayout_code
    ws.relayout_code = lambda: rebuilt.append(1) or real()
    was = ui_draw.input_kind()
    ui_draw.input_kind("touch")
    try:
        drv.touch(400, 420)
        drv.frame(dt)
        painted = ws.frame_state.frames_drawn
        for i in range(12):
            drv.touch_drag(400, 400 - 20 * i)
            drv.frame(dt)
        drv.touch_up()
        drv.frame(dt)
    finally:
        ui_draw.input_kind(was)
    assert ws.frame_state.frames_drawn - painted >= 10, "the drag painted too few frames to say"
    assert len(rebuilt) <= 1, "the Code layout was rebuilt %d times in a drag" % len(rebuilt)


@pytest.mark.parametrize("app", ("appearance", "storybook", "getcarts", "myart"))
def test_an_app_idle_allocates_nothing(result, app):
    info, text = result
    assert info[app + "_open"] is True and info[app + "_top"] == app, text[-3000:]
    _assert_quiet(info[app + "_idle"], app + " idle", text)


@pytest.mark.parametrize("key", ("ach_idle", "ach_scrolled"))
def test_the_achievements_page_allocates_nothing(result, key):
    """Settings' Achievements page, idle at its top and idle scrolled: its
    rows are made when the badges change, never a frame."""
    info, text = result
    assert info["ach_page"] == "achievements", text[-3000:]
    _assert_quiet(info[key], key, text)


def test_the_home_idle_paints_nothing_and_allocates_nothing(result):
    """The launcher's input path runs every frame whether or not it paints:
    a key probe that holds a generator makes its closure cells each call."""
    info, text = result
    assert info["home_top"] == "launcher", text[-3000:]
    assert info["home_idle_drawn"] == 0, info["home_idle_drawn"]
    _assert_quiet(info["home_idle"], "the home idle", text, minute=True)


def _assert_within(deltas, most, what):
    """No frame of `deltas` allocated more than `most` bytes: what the
    next frame gives back is not a frame's (the poller's call straddling
    two readings, SLACK's note)."""
    left = [(k, d) for k, d in enumerate(deltas)
            if d > most and not (k + 1 < len(deltas) and deltas[k + 1] <= most - d)]
    assert not left, "%s: the frames over %d bytes: %s" % (what, most, left[:40])


# What a frame of the T-Deck home allocates while its band moves or settles,
# by keys, under a finger or over a live wallpaper: nothing. Every key the
# band and the frame round it are drawn under is an int a kept list makes
# (`home_band._Keyed`), the badge, the hover, the pointer's snapshot and its
# game publish are written in place, the engine's event is one tuple, and a
# function that holds a closure or a comprehension keeps its cache lookup
# outside it (its cells are made on every call).
HOME_BAND_FRAME = 0
HOME_LIVE_FRAME = 0
HOME_SWIPE_FRAME = 0

# ...but the first frames that draw a card the carousel meets for the first
# time: they make what the card keeps, its picture's name in the engine's
# ring (32 B) and, a card with no cover, its title tile's entry (its block,
# its letter and the array its letter's quads are put in, with the zeroed
# bytes that array is made from: 336-352 B). A fling over cards it has met
# allocates nothing (HOME_SWIPE_FRAME).
HOME_SWIPE_FIRST = 512

# ...and over a live wallpaper, the cart's own `touch()` answers on the
# pointer's press and release edges, which its `_update` asks for (a 4-tuple
# while the pointer stands, a new one where it moved).
TOUCH_ANSWER = 32


def test_a_live_wallpaper_home_frame_allocates_nothing(result):
    """Sakura on the home: every frame paints, and none allocates
    (HOME_LIVE_FRAME); dragged across, the wallpaper holds still and a frame
    allocates no more than the touch answer the cart asks for."""
    info, text = result
    assert info["home_live_anim"], text[-3000:]
    frames = info["home_live"]
    assert len(frames) > 20 and info["home_live_drawn"] == len(frames), (
        info["home_live_drawn"], len(frames))
    _assert_within(frames, HOME_LIVE_FRAME, "a live-wallpaper home frame")
    assert info["home_live_held"] > 0
    drag = [a for a, _drew in info["home_live_drag"]]
    _assert_within(drag, HOME_SWIPE_FRAME + TOUCH_ANSWER, "a live-wallpaper drag frame")


def test_a_home_band_frame_allocates_nothing(result):
    """A card right and back again on the home: the carousel glides, each
    moving frame its band's table pass over the ground, and settles; no
    frame allocates (HOME_BAND_FRAME), and at rest none draws. Each move is
    BAND_STEPS frames on the driver's frame clock, so which frames move is
    the same on a machine of any speed."""
    info, text = result
    band = info["home_band"]
    assert len(band) == BAND_MOVES * BAND_STEPS, len(band)
    assert info["home_band_drawn"] > 20, (info["home_band_drawn"], len(band))
    _assert_within(band, HOME_BAND_FRAME, "a home band frame")
    # the last BAND_REST frames of each move: the carousel at rest
    rest = [k for k in range(len(band)) if k % BAND_STEPS >= BAND_STEPS - BAND_REST]
    assert not any(info["home_band_drew"][k] for k in rest), info["home_band_drew"]


# What a frame of a finger on the icons arrangement may allocate, as the
# median of the frames that drew: a ceiling, not zero (the cells' faces a
# drag brings in are minted, kept, on the frames that meet them).
ICONS_SWIPE_MEDIAN = 256


def _moved(info, key, least):
    """The allocation of each frame of run `key` that drew, at least `least`."""
    moved = [b for b, drew in info[key] if drew]
    assert len(moved) >= least, (key, info[key])
    return moved


def test_a_home_fling_allocates_nothing_over_the_cards_it_has_met(result):
    """The carousel flung by a finger, the swipe, the coast, the glide to
    the nearest card and the rest: the first time over its cards no frame
    allocates more than HOME_SWIPE_FIRST, what those cards keep; flung
    again from its start, no frame allocates (HOME_SWIPE_FRAME)."""
    info, text = result
    run = info["home_fling"]
    _moved(info, "home_fling", 30)
    _assert_within([b for b, _drew in run], HOME_SWIPE_FIRST, "a first fling's frame")
    _assert_quiet([b for b, _drew in run[-30:]], "the carousel at rest", text)
    again = [b for b, _drew in info["home_fling_again"]]
    _moved(info, "home_fling_again", 30)
    _assert_within(again, HOME_SWIPE_FRAME, "a fling frame over the cards met")


def test_the_icons_dragged_and_flung_allocate_under_the_ceiling(result):
    """The icons arrangement dragged up its rows and flung (rows enough to
    run past the glass): the frames that drew allocate a median of no more
    than ICONS_SWIPE_MEDIAN."""
    info, text = result
    assert info["icons_rows"][0] > info["icons_rows"][1], info["icons_rows"]
    for key, least in (("icons_drag", 30), ("icons_fling", 6)):
        moved = sorted(_moved(info, key, least))
        assert moved[len(moved) // 2] <= ICONS_SWIPE_MEDIAN, (key, info[key])


# One answer tuple: a 5-tuple (the card's) is seven words, two 16-byte blocks.
ANSWER = 32
# A Settings frame's own answers: the strings and tuples its rows show, read
# again each frame (`SettingsLayer._value`); the shift frame adds none.
SETTINGS_FRAME = 1024


# The restyled apps are app_layer pages: their drag frames are the engine's,
# held to shifting (My Art's shelf here, which scrolls far enough to say;
# Appearance's and Storybook's in tests/test_shift_apps.py), not to a count
# of cards' answers.
@pytest.mark.parametrize("app", ("myart",))
def test_an_app_drag_is_shift_frames(result, app):
    """The drag frames of an app whose shelf carries its gens shift
    (docs/history/scroll_and_text_2026-10.md §3.3) on the T-Deck's tier: the ring's
    slots and the floor's rects are kept."""
    info, text = result
    drawn = [d for d in info[app + "_drag"] if d[1]]
    shifted = [d for d in drawn if d[2]]
    assert len(shifted) > len(drawn) // 2, (app, len(shifted), len(drawn))


def test_an_idle_settings_page_runs_no_handler_and_allocates_nothing(result):
    """Settings' rows page idle: no handler runs, and a frame allocates
    nothing but the read of the sources that keep no gen, once a second
    (`RowsPage.poll`)."""
    info, text = result
    idle, reads = info["settings_idle"], info["settings_idle_reads"]
    assert info["settings_idle_calls"] == 0
    # the once-a-second read runs on the wall clock, so a loaded machine's
    # 60 frames can hold several: a frame allocates only where one ran
    assert all(b <= 0 or r for b, r in zip(idle, reads)), (idle, reads)
    assert sum(reads) < len(idle) // 2, reads


def test_a_settings_drag_shifts_and_allocates_nothing(result):
    """Settings' rows page dragged and coasting: its frames shift, and a
    shift frame allocates no more than the rows' own answers."""
    info, text = result
    drag = info["settings_drag"]
    drawn = [d for d in drag if d[1]]
    shifted = [d for d in drawn if d[2]]
    assert len(drawn) > 30 and len(shifted) > len(drawn) // 2, (len(shifted), len(drawn))
    over = sorted(d[0] for d in shifted)
    assert over[len(over) // 2] < SETTINGS_FRAME, ("a shift frame's median", over)


# -- the Code tab's paint ------------------------------------------------------
#
# Two per-frame costs of a Code frame on the Waveshare P4, found with
# tools/p4_alloc.py over p4_surface_sweep's Code drag, where they set how
# often the collector came:
#
# * The bar reads the Editor's undo state into its strip key on every painted
#   frame, and while a typing burst was open that read compared the whole
#   source with the burst's start by joining it: ~44 KB a frame for a
#   1759-line cart, through every frame after a keystroke (a press on the
#   Code pane's symbol keys included) until the debounce closed the burst.
# * Each visible line printed its highlight runs as slices of the line, and
#   looked its runs up under a fresh (language, line) key: ~200 bytes a line,
#   every line, every frame. The rows are the text view's now, planned and
#   drawn in C inside `ui.text_view`.
#
# The first is measured here on the board-model MicroPython, over the module
# itself: it allocates nothing.

BURST_DRIVER = r'''
import sys, gc
sys.path.insert(0, @RUNTIME@)
from editors_code import CodeEditor
from history_router import HistoryRouter


class _Run:
    project = None


class _Ws:
    menu_view = "code"
    run = _Run()

    def built(self, attr):
        return None


class _Project:
    def history_for(self, view):
        return router.code_op_history()


ws = _Ws()
ws.editor = CodeEditor("\n".join("x = %d  # a line of a long cart" % i
                                 for i in range(1500)))
ws.run.project = _Project()
router = HistoryRouter(ws, None)
idle = router.bar_undo_bits()
router.code_burst_open()
ws.editor.key(ord("."))
typed = router.bar_undo_bits()
read = router.bar_undo_bits
gc.collect()
gc.disable()
n = 0
m0 = gc.mem_alloc()
while n < 50:
    read()
    n += 1
print("RESULT", idle, typed, gc.mem_alloc() - m0)
'''

def _mp_result(tmp_path, driver, why):
    exe = require_unix_mp(board_model=True, why=why)
    script = tmp_path / "driver.py"
    script.write_text(driver.replace("@RUNTIME@", repr(runtime_tree())))
    out = subprocess.run([exe, "-X", "heapsize=16M", str(script)],
                         capture_output=True, text=True, timeout=60)
    line = [ln for ln in out.stdout.splitlines() if ln.startswith("RESULT ")]
    assert line, out.stdout + out.stderr
    return [int(v) for v in line[0].split()[1:]]


def test_the_bar_undo_read_allocates_nothing_through_a_typing_burst(tmp_path):
    idle, typed, spent = _mp_result(
        tmp_path, BURST_DRIVER,
        "The bar's undo read runs on every painted Editor frame; only the "
        "board-model MicroPython measures what it allocates.")
    assert (idle, typed) == (0, 1), "the burst's edit does not light the bar's undo"
    assert spent == 0, "50 bar undo reads through a typing burst allocated %d bytes" % spent


# What a uitree page's cursor move allocates: the host's hook run with the
# rows it left and is on, the two rows' fields updated in the page's model.
MARK = 256
# What a uitree page's swipe frame allocates: its paint (`CEngine.paint`)
# and its host's begin, two answers a frame.
SWIPE = 2 * ANSWER


def test_the_blocks_outlines_moving_frames_allocate_nothing(result):
    """The Blocks outline, a uitree table of parts: a frame whose cursor
    moved a row draws, and the page's draw allocates no more than the two
    rows the move marks through the page's model (`MARK`); a swipe's
    frames shift, and the page's draw in each allocates no more than a
    uitree page's swipe frame (`SWIPE`)."""
    info, text = result
    tab = "blocks"
    assert info.get(tab + "_view") == tab, text[-3000:]
    # An unlock banner is up for a span of the WALL clock, and no frame under
    # it shifts: one armed while these frames ran makes the count below
    # depend on the machine's speed.
    assert not info[tab + "_banner"], "a badge was earned while the outline was measured"
    walk = info[tab + "_walk"]
    assert sum(1 for d in walk if d[1]) > len(walk) // 2, (tab, walk)
    # The page's draw allocates no more than a move's marks a frame (the
    # Editor's frame around it is not the table's to pin).
    assert info[tab + "_page"] <= MARK * len(walk), (tab, info[tab + "_page"], walk)
    drawn = [d for d in info[tab + "_drag"] if d[1]]
    shifted = [d for d in drawn if d[2]]
    assert len(shifted) > len(drawn) // 2, (tab, len(shifted), len(drawn))
    over = [d for d in drawn if d[0] > SWIPE]
    assert len(over) <= 1, (tab, over)


# What a frame that draws the control center's page again may allocate: the
# page's run of its poll hook, its commit and its paint.
STATUS_REDRAW = 512
# ...and with a page section in it: that page's paint too, over its own
# context, and the slot's rect and focus read back from the engine.
STATUS_PAGE_REDRAW = 1536


def test_a_compiled_status_panel_draws_within_its_ceiling(result):
    """A compiled program's status item's panel (runtime/system/
    status_items.py's Panel) in the handheld's control center: past its
    first frame, a frame that draws it again allocates no more than its
    ceiling."""
    info, text = result
    drawn = info.get("status_panel")
    assert drawn and len(drawn) == 9 and info["status_panel_kind"] == "ControlCenter", text[-3000:]
    assert max(drawn[1:]) <= STATUS_REDRAW, drawn


def test_a_page_status_section_draws_within_its_ceiling(result):
    """A Python item's page section (Music's card) in the handheld's
    control center: past its first frame, a frame that draws the page and
    the section's own page again allocates no more than STATUS_PAGE_REDRAW."""
    info, text = result
    drawn = info.get("status_page")
    assert drawn and len(drawn) == 9 and info["status_page_slot"], text[-3000:]
    assert max(drawn[1:]) <= STATUS_PAGE_REDRAW, drawn


# -- a window dragged on the desk ---------------------------------------------
#
# The P4s' window drag collected for ~100 ms about every 7 s (#249, 2026-11-16):
# a drag frame left ~3.4 KB of garbage on glass. Here the same console boots
# under the windowed tier (WindowedWM, the T-Deck's canvas grown to a desk:
# the shared WM and toolkit, not the P4's PPA canvas), Settings is opened,
# and the kernel's own drag (`moy_loop.drag`, the perf pass's `drag` word)
# moves it by its title strip. A drag frame may allocate the answers the
# drag moved and nothing else: the window's content rect (it moved), and
# the finger's -- the game pointer the console publishes while it is down,
# its mapping, and the pointer state the frame keeps to compare the next
# with. That is DESK_DRAG_FRAME. The WM's own frame -- the window shape's
# signature, the desk's, the backdrop's restore and its history, the
# chrome's and the chips' signatures, the extents and rects -- compares and
# writes in place.

DESK_W, DESK_H = 1024, 600
DESK_DRAG = 90
DESK_DRAG_FRAME = 112

DESK_DRIVER = r'''
import sys
import gc
import json
import _thread
import time
ROOT = @ROOT@
sys.path.insert(0, ROOT + "/stage")
sys.path.insert(0, ROOT + "/fakes")
DONE = _thread.allocate_lock()
DONE.acquire()
FRAME_S = 1 / 60


class _HeldClock:
    def __init__(self):
        self.lt = time.localtime()

    def localtime(self, t=None):
        return self.lt


def main():
    try:
        import fake_machine
        sys.modules["machine"] = fake_machine
        import moycore as _real_moycore
        import moycore_shim
        moycore_shim.install(_real_moycore, moycore_shim)
        sys.modules["moycore"] = moycore_shim
        import moybyte_sd
        moybyte_sd._live_mounted = True
        import device_boot
        import moy_runtime
        import moy_loop
        import bar_layer
        from wm_windowed import WindowedWM

        def _load(self, boot, store):
            carts, root = boot.load_carts(store, [], root=ROOT + "/carts", media="SD")
            import os
            import moy_store_base
            moy_store_base.seeded(root, [n for n in os.listdir(root)
                                         if moy_store_base.builtin_ns(n)])
            self.on_sd = True
            return carts, root, None

        moy_runtime.BusStore.load = _load
        import desktop_spine
        desktop_spine.POWER_SAVE_MS = 0
        build = moy_runtime.build_desktop

        def _windowed(*a, **k):
            k["wm"] = WindowedWM
            k["game_wh"] = (320, 240)
            return build(*a, **k)

        moy_runtime.build_desktop = _windowed
        ws = moy_runtime.run_desktop().ws
        frame = ws.frame
        ws.frame = lambda dt: frame(FRAME_S)
        bar_layer._wc = _HeldClock()
        ws.bar_layer.clock_at = -1
        step = moy_loop.step
        for _ in range(60):
            step()
        ws.open_settings()
        for _ in range(90):
            step()
        wm = ws.wm
        win = wm.windows[wm.z_order[-1]]
        info = {"order": list(wm.z_order), "x0": win.x, "y0": win.y}
        moy_loop.drag(win.x + 30, win.y + max(6, win.title_h // 2), @N@ + 60, 6)
        for _ in range(30):
            step()
        gc.collect()
        gc.disable()
        out = []
        drawn = []
        moved = 0
        for _ in range(@N@):
            n = ws.frame_state.frames_drawn
            x = win.x
            a = gc.mem_alloc()
            step()
            out.append(gc.mem_alloc() - a)
            drawn.append(ws.frame_state.frames_drawn - n)
            moved += win.x != x
        gc.enable()
        info["drag"] = out
        info["drawn"] = drawn
        info["moved"] = moved
        info["dragging"] = wm._drag is not None
        for _ in range(30):
            step()
        # The desk over a live wallpaper: every frame renders the desk.
        ws.look.select_wallpaper("moybyte.sakura", persist=False)
        for _ in range(60):
            step()
        ws.prefs.write_now()        # the guard's heal, written behind, landed first
        info["live_anim"] = ws.wallpaper.is_animating(FRAME_S)
        gc.collect()
        gc.disable()
        live = []
        d0 = ws.frame_state.frames_drawn
        for _ in range(@N@):
            a = gc.mem_alloc()
            step()
            live.append(gc.mem_alloc() - a)
        gc.enable()
        info["live"] = live
        info["live_drawn"] = ws.frame_state.frames_drawn - d0
        # A compiled game full screen in console mode (the console drives
        # its frame: the kernel's front is not this desk's), then on a
        # console played by touch with the touch pad in the bands beside it
        # (touch_pad.py): still, and its stick held over.
        ws.panel_diagonal_in = 7.0
        wm.enter_console()
        for _ in range(30):
            step()
        info["pad_title"] = ws.home.launch_named("Frame Probe")
        for _ in range(60):
            step()

        def _window():
            gc.collect()
            gc.disable()
            out = []
            for _ in range(@N@):
                a = gc.mem_alloc()
                step()
                out.append(gc.mem_alloc() - a)
            gc.enable()
            return out
        info["pad_none"] = _window()
        ws.use_inputs((("touch", "touch"),))
        for _ in range(30):
            step()
        tp = ws.tpad
        info["pad_shows"] = tp.shows()
        info["pad_idle"] = _window()
        # a finger of its own: down on the stick, moved right past its
        # travel, and held there still
        finger = ws.input.source("finger")
        finger.point(tp.cx, tp.cy, True, True)
        step()
        finger.point(tp.cx + 2 * tp.ring, tp.cy, True, False)
        for _ in range(30):
            step()
        info["pad_dirs"] = tp.dirs
        info["pad_held"] = _window()
        info["pad_grab"] = tp.grab
        finger.point(tp.cx + 2 * tp.ring, tp.cy, False, False)
        for _ in range(10):
            step()
        info["pad_let_go"] = tp.dirs
        print("RESULT " + json.dumps(info))
    except BaseException as exc:             # noqa -- say it, then end the run
        sys.print_exception(exc)
    DONE.release()


_thread.stack_size(4 << 20)
_thread.start_new_thread(main, ())
DONE.acquire()
time.sleep_ms(50)
'''


@pytest.fixture(scope="module")
def desk(tmp_path_factory):
    exe = require_unix_mp(
        "moycore", "moy_gfx", "moy_audio", board_model=True,
        why="The desk's window drag allocating nothing of its own is measured "
            "only on the boards' Python heap.")
    dest = tmp_path_factory.mktemp("frame_alloc_desk")
    _stage(dest, exe, desk=True)
    script = dest / "driver.py"
    script.write_text(DESK_DRIVER.replace("@ROOT@", repr(str(dest)))
                      .replace("@N@", str(DESK_DRAG)))
    out = subprocess.run([exe, "-X", "heapsize=64M", str(script)],
                         stdin=subprocess.PIPE, capture_output=True, text=True,
                         timeout=600)
    text = out.stdout + out.stderr
    for line in text.splitlines():
        if line.startswith("RESULT "):
            return json.loads(line[7:]), text
    raise AssertionError("the desk driver reported nothing:\n" + text[-4000:])


def test_the_touch_pad_beside_a_game_allocates_nothing_of_its_own(desk):
    """The touch pad stands beside a full-screen game on a touch console
    (runtime/shell/touch_pad.py): a frame with it still, and one with its
    stick held over, allocates no more than the same play without it."""
    info, text = desk
    assert info["pad_title"] == "Frame Probe" and info["pad_shows"], text[-3000:]
    assert info["pad_dirs"] == 2 and info["pad_grab"] == 1, "the stick holds right"
    assert info["pad_let_go"] == 0, "and springs back"
    base = max(info["pad_none"])
    assert max(info["pad_idle"]) <= base, (info["pad_none"], info["pad_idle"])
    assert max(info["pad_held"]) <= base, (info["pad_none"], info["pad_held"])


def test_the_desk_drag_moves_a_window_and_paints_every_frame(desk):
    info, text = desk
    assert info["order"] == ["settings"] and info["dragging"], text[-3000:]
    assert info["drawn"] == [1] * DESK_DRAG, info["drawn"]
    assert info["moved"] >= DESK_DRAG * 3 // 4, info["moved"]


# What a desk frame over a live wallpaper may allocate: the desk renders
# whole every frame, its column, quiet rectangles and tiles' look kept
# (`_BackdropLayer._icon_rects`); what is left is the windows' chrome and
# the taskbar's chips, which every desk repaint draws (2026-11-18: 448 B,
# down from 3.3 KB).
DESK_LIVE_FRAME = 512


def test_a_live_wallpaper_desk_frame_allocates_under_its_ceiling(desk):
    info, text = desk
    assert info["live_anim"], text[-2000:]
    assert info["live_drawn"] == DESK_DRAG, info["live_drawn"]
    assert max(info["live"]) <= DESK_LIVE_FRAME, (
        "a live-wallpaper desk frame allocated over %d bytes: %s"
        % (DESK_LIVE_FRAME, info["live"]))


def test_a_desk_drag_frame_allocates_only_the_answers_the_drag_moved(desk):
    info, text = desk
    drag = info["drag"]
    assert max(drag) <= DESK_DRAG_FRAME, (
        "a window drag frame allocated over %d bytes: %s" % (DESK_DRAG_FRAME, drag))


MATCH_DRIVER = r'''
import sys
sys.path.insert(0, @RUNTIME@)
import gc
import players

NAMES = ("left", "right", "up", "down", "a", "b", "x", "y")
MASKS = ((5, 3), (5, 0), (0, 3), (17, 130))


class M:
    """The C session's face as LockstepSession reads it, values held in
    advance: what is measured is the console's Python around the C."""
    index = 0
    seed = 1
    session = 0
    config = None
    frame_seed = 12345
    waiting = False
    frame = 7

    def __init__(self):
        self.held = MASKS[0]

    def world_due(self):
        return False

    def advance(self, mask, now):
        return 1


class Inp:
    def held(self, name, player=None):
        return name == "left" or name == "a"


inp = Inp()
m = M()
s = players.LockstepSession(0, 1, None, NAMES, players.PlayerRouter(inp), _m=m)


def tick(k):
    m.held = MASKS[k & 3]
    s.advance(players.mask_of(inp, NAMES, None), k)
    s.waiting
    s.frame


for k in range(8):
    tick(k)
gc.collect()
m0 = gc.mem_alloc()
for k in range(200):
    tick(k)
spent = gc.mem_alloc() - m0
r = s.local
print("RESULT", spent, int(r.held("a")), int(r.pressed("left")))
'''


def test_a_match_tick_allocates_nothing_around_the_c(tmp_path):
    """A lockstep tick's Python on a board (2026-11-07): the buttons' mask,
    both player slots' held and press edge, the forwarded reads of the
    session. On glass a Python Brick Siege match collected every 13 s on
    the T-Deck and the Guition S3 (~200 ms each, a tick lost for every 33)
    against once in 40-115 s solo: the tick allocated ~600 bytes, enumerate's
    tuples, two new sets a slot and a copy of the instance's __dict__ at
    every forwarded read."""
    spent, held, pressed = _mp_result(
        tmp_path, MATCH_DRIVER,
        "A match tick's Python runs 30 times a second on both consoles; only "
        "the board-model MicroPython measures what it allocates.")
    assert (held, pressed) == (1, 1), "the slots read the last tick's masks"
    assert spent == 0, "200 match ticks allocated %d bytes" % spent


@pytest.mark.parametrize("widget,kind", (("clock", "MonthView"), ("control", "ControlCenter")))
def test_an_open_bar_popover_idles_allocating_nothing(result, widget, kind):
    """A handheld's bar popover open and idle: its frames allocate nothing
    (a modal layer's pointer once made a tuple a frame, its component's
    handler a bound method and an argument tuple)."""
    info, text = result
    assert info["pop_%s_kind" % widget] == kind, text[-3000:]
    _assert_quiet(info["pop_%s_idle" % widget], "%s popover idle" % widget, text)


# What fifteen steps of an open popover allocate, in bytes, on the popover
# drawn with today's verbs: a paged month 416 a step (the frame that paints
# the card), a Volume step 3392 to 3408 (the stepped level marks the whole
# frame, whose repaint of the home under it differs by a block from run to
# run) and 160 the frame after. A port of the popover must not cost more
# than these, POPOVER_STEP_SLACK a step aside.
POPOVER_STEPS = {"clock": 6240, "control": 53280}
POPOVER_STEP_SLACK = 32


@pytest.mark.parametrize("widget", ("clock", "control"))
def test_an_open_bar_popover_steps_allocating_no_more_than_on_todays_verbs(result, widget):
    """The popover stepped as its keys step it (the month paged, the
    control center's Volume moved), each step's frames together."""
    info, text = result
    assert info["pop_%s_moved" % widget], "the steps moved nothing on the %s popover" % widget
    got = info["pop_%s_stepped" % widget]
    assert len(got) == 60, len(got)
    assert sum(got) <= POPOVER_STEPS[widget] + 15 * POPOVER_STEP_SLACK, (
        widget, sum(got), [d for d in got if d][:20])


# -- a game's pages (docs/future/world2d_2026-12.md §B3, spike S1) ------------

GAME_PAGES = r'''
def _pressing(loop, ms, least, keys):
    """What each frame allocates while the buttons `keys` are pressed in
    turn (`set_held`, as an on-glass check presses them), each held three
    frames of every eight."""
    from gc import mem_alloc
    inp = loop.ws.input
    out = []
    n = 0
    t0 = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), t0) < ms or n < least:
        k = keys[(n // 8) % len(keys)]
        if n % 8 == 0:
            inp.set_held(k, True)
        elif n % 8 == 3:
            inp.set_held(k, False)
        n += 1
        a = mem_alloc()
        loop.step()
        out.append(mem_alloc() - a)
    for k in keys:
        inp.set_held(k, False)
    return out


def _game_open(loop, title):
    ws = loop.ws
    if ws.run.player.ns is not None:
        ws.spine.exit()
    for _ in range(30):
        loop.step()
    got = ws.home.launch_named(title)
    for _ in range(60):
        loop.step()
    t0 = time.ticks_ms()
    while ws.toast_until and time.ticks_diff(ws.toast_until, time.ticks_ms()) > 0:
        loop.step()
        if time.ticks_diff(time.ticks_ms(), t0) > 10000:
            break
    return got


def _gt_focus(ws):
    gt = ws.run.player.game_ui
    return gt.host.focused() if gt is not None and gt.host is not None else None


def _top(ws):
    gt = ws.run.player.game_ui
    eng = gt.eng if gt is not None else None
    return None if eng is None or eng._shut else eng.pages[-1].__name__


def game_pages(loop):
    _no_idle_collect()
    ws = loop.ws
    for _ in range(30):
        loop.step()
    info = {"title": _game_open(loop, "Harpoon UI")}
    info["error"] = str(ws.cart_error)
    info["top"] = _top(ws)
    gc.collect()
    gc.disable()
    d0 = ws.frame_state.frames_drawn
    info["title_idle"] = _frames(loop, @WINDOW_MS@, False, @MIN_FRAMES@)
    info["title_drawn"] = ws.frame_state.frames_drawn - d0
    gc.enable()
    _pressing(loop, 0, 8, ("run",))               # Enter: Play
    info["pick_top"] = _top(ws)
    _pressing(loop, 0, 32, ("down", "up"))      # the steps' first edges, settled
    gc.collect()
    gc.disable()
    info["pick_steps"] = _pressing(loop, @WINDOW_MS@, @MIN_FRAMES@, ("down", "up"))
    gc.enable()
    info["pick_focus"] = [_gt_focus(ws)]
    for k in ("down", "up"):
        _pressing(loop, 0, 8, (k,))
        info["pick_focus"].append(_gt_focus(ws))
    gc.enable()
    for hud in (0, 1):
        info["play_title_%d" % hud] = _game_open(loop, "Harpoon HUD %d" % hud)
        info["play_top_%d" % hud] = _top(ws)
        ws.ns["srand"](7)                   # both runs play the one game
        ws.run.player.game_ui.run(ws.ns["new_game"])
        for _ in range(60):
            loop.step()
        gc.collect()
        gc.disable()
        info["play_%d" % hud] = _frames(loop, @WINDOW_MS@, False, @MIN_FRAMES@)
        gc.enable()
        info["play_error_%d" % hud] = str(ws.cart_error)
    print("RESULT " + json.dumps(info))
'''


def _stage_game_pages(dest):
    """Harpoon UI, and two copies of it in autoplay, its score printed (HUD
    0) and on a running page (HUD 1), staged as the card's built-ins."""
    src = ROOT / "tests" / "fixtures" / "game_ui" / "harpoon_ui.moy"
    for name, title, config in (("harpoon_ui", "Harpoon UI", {}),
                                ("harpoon_hud_0", "Harpoon HUD 0", {"autoplay": 1, "hud_layer": 0}),
                                ("harpoon_hud_1", "Harpoon HUD 1", {"autoplay": 1, "hud_layer": 1})):
        d = dest / "carts" / ("moybyte.%s.moy" % name)
        shutil.copytree(src, d)
        man = json.loads((d / "manifest.json").read_text())
        man["title"] = title
        man["id"] = "moybyte." + name
        man["moybyte"]["system"] = True
        man["moybyte"]["config"].update(config)
        (d / "manifest.json").write_text(json.dumps(man))


@pytest.fixture(scope="module")
def game_result(tmp_path_factory, once):
    return once("frame_alloc_game_pages", lambda: _run(
        tmp_path_factory.mktemp("frame_alloc_game_pages"), entry="game_pages",
        more=GAME_PAGES.replace("@WINDOW_MS@", str(WINDOW_MS)).replace("@MIN_FRAMES@", str(MIN_FRAMES)),
        stage=_stage_game_pages,
        why="This is the only check that a game's pages allocate nothing on a frame."))


def test_a_game_page_over_its_held_frame_idles_allocating_nothing(game_result):
    """Harpoon UI's title, a page that pauses the game: its idle frames draw
    nothing and allocate nothing."""
    info, text = game_result
    assert info["title"] == "Harpoon UI" and info["error"] == "None", text[-3000:]
    assert info["top"] == "title", text[-3000:]
    _assert_quiet(info["title_idle"], "a game's title page idle", text)


def test_a_game_page_steps_its_focus_allocating_nothing(game_result):
    """The player pick, its focus stepped down and up by the keys: a step
    repaints the page over the held frame and allocates nothing."""
    info, text = game_result
    assert info["pick_top"] == "pick", text[-3000:]
    assert info["pick_focus"][1:] == ["multi", "single"], text[-3000:]
    _assert_quiet(info["pick_steps"], "a game's page stepped", text)


def test_a_running_page_costs_a_play_frame_nothing_more(game_result):
    """Harpoon UI in autoplay, its score line printed by `_draw` (HUD 0) and
    a `world="run"` page painted into a layer on change (HUD 1). The game's
    own Python allocates on every frame either way (its `print` strings,
    its lists); the band's paints and the layer's copy add nothing to it."""
    info, text = game_result
    for hud in (0, 1):
        assert info["play_error_%d" % hud] == "None", text[-3000:]
    assert info["play_top_0"] is None and info["play_top_1"] == "hud", text[-3000:]
    printed, paged = info["play_0"], info["play_1"]
    per = sum(printed) / len(printed)
    assert sum(paged) / len(paged) <= per + SLACK / len(paged), (
        "a play frame under a running page: %d bytes a frame, %d with the score printed"
        % (sum(paged) / len(paged), per), [d for d in paged if d][:40])


# -- a world cart, its actors spawned and removed in play (docs/moy_cart_api.md,
#    "The event world") ----------------------------------------------------------

WORLD_PLAY = r'''
def _pointing(loop, n):
    from gc import mem_alloc
    p = loop.ws.pointer
    out = []
    for i in range(n + 8):
        p.move(3 if i & 8 else -3, 1)
        a = mem_alloc()
        loop.step()
        if i >= 8:                              # (each buffer's first save under it is made once)
            out.append(mem_alloc() - a)
        assert p.visible
    return out


def world_play(loop):
    _no_idle_collect()
    ws = loop.ws
    for _ in range(30):
        loop.step()
    info = {"title": _game_open(loop, "World Swarm"), "error": str(ws.cart_error)}
    st = ws.ns["stage"]
    at = lambda: [st.ticks, st.score, st.pops, ws.ns["world"].count("shot")]
    before = at()
    gc.collect()
    gc.disable()
    info["idle"] = _frames(loop, @WINDOW_MS@, False, @MIN_FRAMES@)
    info["held"] = _pressing(loop, @WINDOW_MS@, @MIN_FRAMES@, ("up", "left"))
    info["pointer"] = _pointing(loop, 60)
    gc.enable()
    info["at"] = [before, at()]
    info["after"] = str(ws.cart_error)
    print("RESULT " + json.dumps(info))
'''


def _stage_fonts(dest, board=TDECK):
    """The fonts and the pointer's art, as `board`'s image carries them."""
    from tools import make_font
    (dest / "fakes" / "fonts_data.py").write_text(
        make_font.render_module(make_font.board_fonts(board)))


POINTER_LATE = r'''
def pointer_late(loop):
    ws = loop.ws
    p = ws.pointer
    p.visible = False                       # at rest for longer than the boot took
    for _ in range(10):
        loop.step()
    info = {"hidden": not p.visible, "frames": ws.frame_state.frames_drawn}
    p.move(4, 4)
    loop.step()
    loop.step()
    info["shown"] = p.visible and ws.pointer_box() is not None
    # a font in another's place, for what a person changes, is no mistake
    ws.look.set_pointer_size(True, persist=False)
    ws.look.set_theme("blocks", persist=False)
    for _ in range(10):
        p.move(1, 0)
        loop.step()
    info["theme"] = ws.look.theme_name
    print("RESULT " + json.dumps(info))
'''


def test_a_pointer_first_shown_after_the_boot_makes_no_lasting_block(tmp_path):
    """A pointer at rest is hidden after two seconds, so a boot that takes
    longer paints its first frame without it: its font is loaded by then all
    the same, and the roll that shows it makes no block that lasts (THE LATE
    CHECK, native/moy_kernel/moy_kmem.h, would end the run). A theme and a
    pointer size picked then load theirs."""
    info, text = _run(tmp_path, entry="pointer_late", more=POINTER_LATE, stage=_stage_fonts,
                      why="This is the only check that the pointer's font is the boot's.")
    assert info["hidden"] and info["frames"] > 0 and info["shown"], text[-3000:]
    assert info["theme"] == "blocks", text[-3000:]


def test_a_world_cart_s_frames_with_spawns_in_play_allocate_nothing(tmp_path):
    """A shot spawned every tick and removed where it hits or leaves, loops
    and queries, handlers of every event, the draw: an actor is a value and
    the world's tables are made at launch, so a frame allocates nothing, from
    the launch's first ones, under a pointer still on the glass or moving."""
    def stage(dest):
        _stage_fonts(dest)
        d = dest / "carts" / "moybyte.world_swarm.moy"
        shutil.copytree(ROOT / "tests" / "fixtures" / "world2d" / "swarm.moy", d)
        man = json.loads((d / "manifest.json").read_text())
        man["moybyte"]["system"] = True
        (d / "manifest.json").write_text(json.dumps(man))
    more = GAME_PAGES[:GAME_PAGES.index("def _gt_focus")] + WORLD_PLAY
    info, text = _run(tmp_path, entry="world_play",
                      more=more.replace("@WINDOW_MS@", str(WINDOW_MS)).replace("@MIN_FRAMES@", str(MIN_FRAMES)),
                      stage=stage, why="This is the only check that a world cart's play allocates nothing.")
    assert info["title"] == "World Swarm" and info["error"] == info["after"] == "None", text[-3000:]
    (t0, s0, p0, _n0), (t1, s1, p1, _n1) = info["at"]
    assert t1 - t0 > 100 and s1 > s0 and p1 > p0, info["at"]
    _assert_quiet(info["idle"], "a world cart's play frame", text)
    _assert_quiet(info["held"], "a world cart's play frame with buttons pressed", text)
    _assert_quiet(info["pointer"], "a play frame under a moving pointer", text)
