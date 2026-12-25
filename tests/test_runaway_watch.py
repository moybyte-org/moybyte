"""The runaway watch (native/moy_play/moy_play.h, docs/history/kernel_cartpath_2026-10.md
§8.2): a tick that has not come back after its budget is ended from the
watcher's thread, and the run reads as raised with the panel's stuck words.

What each check watches for:

  * a Lua loop that never ends is ended on the line it is on, and crash-to-code
    lands there, under the stuck title;
  * pcall inside the cart does not swallow it;
  * a tick that does come back is never ended, however long the frames
    between ticks are;
  * a compiled cart's loop is terminated, at the import it calls or at its
    branch back, in `_init` as in a tick;
  * the budget's rule: MOY_PLAY_STUCK_SLOTS of the pacing slot, clamped.
"""

import os
import time
import types

import pytest

from runtime import host_app, moy_carts
from tools import wat
from ws_helpers import build_ws

BUDGET_MS = 300


def _need_lua():
    from runtime import lua_binding
    if not lua_binding.HostLuaRun.available():
        pytest.skip("host lua binding not built (needs a C compiler)")


@pytest.fixture
def watch():
    from runtime import moy_play
    moy_play.watch(BUDGET_MS)
    yield moy_play
    moy_play.watch(0)


def _open(ws, cart):
    ws.launcher.items.append(cart)
    for i, c in enumerate(ws.launcher.items):
        if c["title"] == cart["title"]:
            ws.launcher.sel = i
            ws.open()
            return
    raise AssertionError(cart["title"])


def _lua_ws(tmp_path, title, src):
    ws = build_ws(tmp_path)
    cart = moy_carts.create(title, str(tmp_path / "carts"), src=src, runtime="lua",
                            main="main.lua")
    _open(ws, cart)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    return ws


LOOP = """n = 0
function _update()
  n = n + 1
  if n > 2 then
    while true do n = n + 1 end
  end
end
function _draw() cls(1) end
"""


def test_a_lua_loop_that_never_ends_is_ended_on_its_line(tmp_path, watch):
    _need_lua()
    from runtime import chrome_ops
    ws = _lua_ws(tmp_path, "Loop Lua", LOOP)
    t0 = time.monotonic()
    for _ in range(3):
        ws.frame(1 / 30)
    took = time.monotonic() - t0
    err = ws.run.player.cart_error
    assert err is not None and "stuck: one frame ran over 1 s" in err, err
    assert ws.run.player.crash_line == 5, (ws.run.player.crash_line, err)
    assert BUDGET_MS / 1000.0 <= took < 5.0, took
    info = watch.info()
    assert info[14] is True and err.endswith(info[7]), info
    assert chrome_ops.crash_title(err, 5) == "Got stuck on line 5."


def test_pcall_does_not_keep_a_stuck_lua_frame_alive(tmp_path, watch):
    _need_lua()
    ws = _lua_ws(tmp_path, "Pcall Lua", """function _update()
  while true do
    pcall(function() while true do end end)
  end
end
""")
    ws.frame(1 / 30)
    err = ws.run.player.cart_error
    assert err is not None and "stuck:" in err, err
    assert watch.info()[14] is True


def test_a_tick_that_comes_back_is_never_ended(tmp_path, watch):
    """The budget is a tick's, not the time between ticks: a run whose
    frames are far apart, each one quick, runs on."""
    _need_lua()
    ws = _lua_ws(tmp_path, "Slow Lua", """n = 0
function _update() n = n + 1 end
function _draw() cls(n % 16) end
""")
    for _ in range(3):
        ws.frame(1 / 30)
        time.sleep(BUDGET_MS * 1.5 / 1000.0)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    assert watch.info()[14] is False


def test_an_ordinary_raise_keeps_the_crash_title(tmp_path, watch):
    _need_lua()
    from runtime import chrome_ops
    ws = _lua_ws(tmp_path, "Boom Lua", "function _update()\n  error('boom')\nend\n")
    ws.frame(1 / 30)
    err = ws.run.player.cart_error
    assert "boom" in err and watch.info()[14] is False
    assert chrome_ops.crash_title(err, 2) == "Stopped on line 2."
    assert chrome_ops.crash_title(err, None) == "Stopped."


SPIN = """(module
  (import "moy" "btn" (func $btn (param i32 i32) (result i32)))
  (memory (export "memory") 1 1)
  (global $n (mut i32) (i32.const 0))
  (func (export "_init"))
  (func (export "_update") (param $dt f32)
    (global.set $n (i32.add (global.get $n) (i32.const 1)))
    (if (i32.gt_s (global.get $n) (i32.const 2))
      (then (loop $ever (drop (call $btn (i32.const 0) (i32.const 0))) (br $ever)))))
  (func (export "_draw")))
"""


CALL = "(drop (call $btn (i32.const 0) (i32.const 0)))"


@pytest.mark.parametrize("wat_src", (SPIN, SPIN.replace(CALL, "")), ids=("import", "none"))
def test_a_compiled_loop_that_never_ends_is_terminated(tmp_path, watch, wat_src):
    """At its import call or, on the interpreter, at the loop's own branch
    back: Retro's NES module boots without a call for longer than a P4's task
    watchdog waits, and the board restarted."""
    from runtime import moy_wasm, wasm_binding
    if not moy_wasm.available():
        pytest.skip("no host wasm binding: %s" % (wasm_binding.why_unavailable() or "?"))
    root = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(root)
    d = os.path.join(root, "spin.moy")
    os.makedirs(d)
    with open(os.path.join(d, "manifest.json"), "w") as f:
        f.write('{"format": "moy-1", "title": "Spin Wasm", "runtime": "wasm", '
                '"main": "main.wasm", "memory": 1}')
    with open(os.path.join(d, "main.wasm"), "wb") as f:
        f.write(wat.assemble(wat_src))
    ws = host_app.build_workstation(root)
    cart = next(c for c in ws.carts.all if c["title"] == "Spin Wasm")
    for i, c in enumerate(ws.launcher.items):
        if c["title"] == cart["title"]:
            ws.launcher.sel = i
            ws.open()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    for _ in range(3):
        ws.frame(1 / 30)
    err = ws.run.player.cart_error
    assert err is not None and "stuck: one frame ran over 1 s" in err, err
    assert watch.info()[14] is True


SPIN_INIT = """(module
  (import "moy" "btn" (func $btn (param i32 i32) (result i32)))
  (memory (export "memory") 1 1)
  (func (export "_init")
    (loop $ever (drop (call $btn (i32.const 0) (i32.const 0))) (br $ever)))
  (func (export "_update") (param $dt f32))
  (func (export "_draw")))
"""


def test_a_compiled_init_that_never_ends_is_terminated_too(tmp_path, watch):
    """A cart that boots inside `_init` (Retro's emulators do) on an
    interpreter too slow for it gave no frame, and the console's task, which
    waits for `_init`, fed no task watchdog: the board restarted. The open
    runs under the watch, and ends as the stuck panel."""
    from runtime import moy_wasm, wasm_binding
    if not moy_wasm.available():
        pytest.skip("no host wasm binding: %s" % (wasm_binding.why_unavailable() or "?"))
    root = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(root)
    d = os.path.join(root, "spin.moy")
    os.makedirs(d)
    with open(os.path.join(d, "manifest.json"), "w") as f:
        f.write('{"format": "moy-1", "title": "Spin Init", "runtime": "wasm", '
                '"main": "main.wasm", "memory": 1}')
    with open(os.path.join(d, "main.wasm"), "wb") as f:
        f.write(wat.assemble(SPIN_INIT))
    ws = host_app.build_workstation(root)
    for i, c in enumerate(ws.launcher.items):
        if c["title"] == "Spin Init":
            ws.launcher.sel = i
            t0 = time.monotonic()
            ws.open()
            took = time.monotonic() - t0
    err = ws.run.player.cart_error
    assert err is not None and "stuck: one frame ran over 1 s" in err, err
    assert took < 5, took


def test_a_start_has_all_the_task_watchdog_gives_less_its_spare():
    """A start that is slow by right (a big cart read from a card) is not
    cut at a tick's budget: its own sits just under the boards' task
    watchdog (CONFIG_ESP_TASK_WDT_TIMEOUT_S), which every console board
    sets the same, and over a tick's longest."""
    import re
    from runtime import moy_play
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "native", "moy_play", "moy_play.h")) as f:
        c = {k: int(v) for k, v in re.findall(r"#define (MOY_PLAY_\w+_MS) (\d+)u", f.read())}
    spare, floor = c["MOY_PLAY_OPEN_SPARE_MS"], c["MOY_PLAY_OPEN_MS"]
    assert moy_play.watch_open_ms() == floor > c["MOY_PLAY_STUCK_MAX_MS"]
    seen = set()
    fw = os.path.join(root, "firmware")
    for board in sorted(os.listdir(fw)):
        boards = os.path.join(fw, board, "boards")
        for root, _dirs, files in os.walk(boards) if os.path.isdir(boards) else ():
            for name in files:
                if name.startswith("sdkconfig"):
                    with open(os.path.join(root, name)) as f:
                        seen.update(int(v) for v in re.findall(
                            r"^CONFIG_ESP_TASK_WDT_TIMEOUT_S=(\d+)", f.read(), re.M))
    assert seen and all(t * 1000 - spare == floor for t in seen), seen


def test_a_tick_begun_after_the_poll_read_its_clock_is_not_past_its_budget():
    """A FALSE STUCK (T-Deck, a Lua match, 2026-11-27): the watcher read its
    clock, waited for the lock while the run's task began the next tick, and
    `now - since` came out negative, which as an unsigned number is past
    every budget. The poll reads the clock under the lock now, and the
    comparison is wrap-safe besides."""
    import ctypes
    from runtime import moy_play
    _need_lua()
    d, _ = moy_play._play()
    over = d.moy_play_watch_over
    over.argtypes = [ctypes.c_uint32] * 3
    over.restype = ctypes.c_bool
    assert not over(1000, 1001, 4000), "a clock read before the tick began"
    assert not over(1000, 1000, 4000)
    assert not over(4999, 1000, 4000)
    assert over(5000, 1000, 4000)
    assert over(3000, 0xFFFFF000, 4000) and not over(0x10, 0xFFFFFFF0, 4000), \
        "across the clock's wrap"


def test_the_stuck_words_and_the_budget_rule_are_the_tables():
    from runtime import chrome_ops
    assert chrome_ops.say_title(chrome_ops.SAY_STUCK) == "Got stuck."
    assert chrome_ops.say_title(chrome_ops.SAY_FIT) == "Too big for this console."
    assert chrome_ops.say_title(chrome_ops.SAY_NEWER) == "Needs a newer console."
    assert chrome_ops.newer_text(["a", "b"]) == (
        "It uses a, b. Update in Settings, then try again.")
    # docs/os_voice_v1.md's law 3 and §3.2: none of the banned words, no "I".
    for say in range(4):
        t = chrome_ops.say_title(say, 3).lower()
        assert not any(w in t.split() for w in ("error", "failed", "i", "we")), t
    h = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "native", "moy_play", "moy_play.h")).read()
    # Under every board's task-watchdog timeout (15 s in each sdkconfig.board).
    assert "#define MOY_PLAY_STUCK_MAX_MS 10000u" in h


def test_a_stuck_compiled_run_paints_its_stop_card_on_the_next_frame(tmp_path, watch):
    """The stop card opens inside the frame that draws the stopped run, past
    the stack that frame paints; that frame owes the next one, which paints
    the card -- a stopped run animates nothing else that would."""
    from runtime import moy_wasm, wasm_binding
    if not moy_wasm.available():
        pytest.skip("no host wasm binding: %s" % (wasm_binding.why_unavailable() or "?"))
    root = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(root)
    d = os.path.join(root, "spin.moy")
    os.makedirs(d)
    with open(os.path.join(d, "manifest.json"), "w") as f:
        f.write('{"format": "moy-1", "title": "Spin Wasm", "runtime": "wasm", '
                '"main": "main.wasm", "memory": 1}')
    with open(os.path.join(d, "main.wasm"), "wb") as f:
        f.write(wat.assemble(SPIN))
    ws = host_app.build_workstation(root)
    for i, c in enumerate(ws.launcher.items):
        if c["title"] == "Spin Wasm":
            ws.launcher.sel = i
            ws.open()
    painted = []
    draw = ws.pause_layer.draw
    ws.pause_layer.draw = lambda dt: (painted.append(ws.frame_state.frames_drawn), draw(dt))
    for _ in range(4):
        ws.frame(1 / 30)
        if ws.pause.open:
            break
    assert ws.pause.open and ws.pause.stopped, ws.run.player.cart_error
    assert ws.frame_state.dirty, "the frame that opened the stop card owes the next one"
    ws.frame(1 / 30)
    assert painted, "the next frame paints the stop card"


def test_a_stuck_guest_leaves_the_match_and_the_host_is_told(tmp_path, monkeypatch, watch):
    """The guest's compiled cart loops without an import call in a match: its
    console shows its own stuck panel and leaves, and the host's End card says
    the game stopped there, where it waited and then said "Lost"."""
    from runtime import moy_wasm, wasm_binding
    from tests import test_elf_seats as pair
    if not moy_wasm.available():
        pytest.skip("no host wasm binding: %s" % (wasm_binding.why_unavailable() or "?"))
    plays = SPIN.replace(CALL, "").replace("(i32.const 2)", "(i32.const 1000000)")
    dirs = {}
    for name, src in (("good.moy", plays), ("bad.moy", SPIN.replace(CALL, ""))):
        d = tmp_path / name
        d.mkdir()
        (d / "manifest.json").write_text(
            '{"format": "moy-1", "id": "elf.seats", "title": "Seats Native", "runtime": "wasm", '
            '"main": "main.wasm", "memory": 1, "players": [1, 2]}')
        (d / "main.wasm").write_bytes(wat.assemble(src))
        dirs[name] = str(d)
    real, left = pair._install, ["good.moy", "bad.moy"]
    monkeypatch.setattr(pair, "_install",
                        lambda ws, _src, *a: real(ws, dirs[left.pop(0)], *a))
    clock, (a, b) = pair._match(tmp_path, monkeypatch, {"elf_seats": None}, (None, None),
                                {"moybyte": {"permissions": ["multiplayer"]}})
    said = []
    a.link._on_end = lambda ws, title, why: said.append(why)
    for _ in range(60):
        clock.advance(17)
        for ws in (a, b):
            ws.input.begin_frame()
            ws.link.poll(ws)
            ws.frame(0.017)
    assert "stuck: one frame ran over 1 s" in b.run.player.cart_error
    assert b.netplay is None and b.run.player.netplay is None and b.link.session is None
    assert said == ["n1's game stopped"], said
    assert a.netplay is None and a.run.player.cart_error is None


# -- a Python run, the watch's guest ---------------------------------------------

def _py_ws(tmp_path, title, src):
    ws = build_ws(tmp_path)
    _open(ws, moy_carts.create(title, str(tmp_path / "carts"), src=src))
    return ws


def test_a_python_loop_that_never_ends_is_ended_on_its_line(tmp_path, watch):
    """`except Exception` lets the watch's stop by, and the run after it is
    not hit by it."""
    from runtime import chrome_ops
    ws = _py_ws(tmp_path, "Loop Py", """n = 0
def _update(dt):
    global n
    n += 1
    while n > 2:
        n = 3               # CPython 3.10 takes nothing at a loop's own `try`
        try:
            btn(0)
        except Exception:
            pass
def _draw():
    cls(1)
""")
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    t0 = time.monotonic()
    for _ in range(3):
        ws.frame(1 / 30)
    took = time.monotonic() - t0
    err = ws.run.player.cart_error
    assert err == "stuck: one frame ran over 1 s. Look for a loop that never ends.", err
    assert ws.run.player.crash_line in (5, 6, 7, 8), ws.run.player.crash_line
    assert BUDGET_MS / 1000.0 <= took < 5.0, took
    assert chrome_ops.crash_title(err, 5) == "Got stuck on line 5."
    ws.frame(1 / 30)
    assert ws.run.player.cart_error == err


def test_a_python_start_that_never_ends_is_ended(tmp_path, watch):
    ws = _py_ws(tmp_path, "Start Py", "def _init():\n    while True:\n        pass\n")
    p = ws.run.player
    assert "stuck: " in p.cart_error and p.crash_line in (2, 3), (p.cart_error, p.crash_line)


def test_a_slow_python_frame_within_its_budget_runs_on(tmp_path, watch):
    ws = _py_ws(tmp_path, "Slow Py", "import time\ndef _update(dt):\n    time.sleep(0.1)\n")
    for _ in range(5):
        ws.frame(1 / 30)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error


def test_a_long_tick_feeds_the_task_watchdog_as_it_ends(watch):
    """Each run of a frame is held to its own budget; two that use it up
    may not pass the watchdog's timeout together."""
    watch.watch(5000)
    was = watch.fed()
    watch.guest(0, 0, int)
    assert watch.fed() == was, "an ordinary tick feeds nothing"
    watch.guest(0, 0, time.sleep, 1.05)
    assert watch.fed() == was + 1


def test_a_traced_python_tick_is_not_watched(watch):
    """Under a debugger a stop is a person's."""
    import sys
    from runtime import moy_play
    had = sys.gettrace()
    sys.settrace(lambda *a: None)
    try:
        moy_play.guest(0, 0, time.sleep, 2 * BUDGET_MS / 1000.0)
        sum(range(1000))
    finally:
        sys.settrace(had)


# Run apart: the fault it looks for is a call that never returns.
AFTER = """
import sys, time
from runtime import moy_play
moy_play.watch(100)

def spin():
    while True:
        pass

def late():
    try:
        spin()
    except moy_play.Stuck:
        pass

for fn in (spin, late):
    try:
        moy_play.guest(0, 0, fn)
    except moy_play.Stuck:
        pass
# Calls that end about when the watcher stops them, whichever is first.
ended = stopped = 0
for i in range(60):
    try:
        moy_play.guest(0, 0, time.sleep, 0.095 + i % 12 * 0.005)
        ended += 1
    except moy_play.Stuck:
        stopped += 1
    for _ in range(2000):       # one raised out here ends the script
        pass
seen = []
sys.settrace(lambda *a: seen.append(a[1]))
(lambda: None)()
sys.settrace(None)
print("over", ended > 0, stopped > 0, "call" in seen)
"""


def test_nothing_is_raised_or_left_pending_once_a_python_tick_is_over():
    """CPython 3.11 spun at the first traced call after a stop whose pending
    mark was left on (a debugger, a coverage run, the traced tick above)."""
    import subprocess
    import sys
    got = subprocess.run([sys.executable, "-c", AFTER], capture_output=True, text=True,
                         timeout=120, cwd=os.path.dirname(os.path.dirname(__file__)))
    assert got.stdout.split("\n")[0] == "over True True True", got.stdout + got.stderr


# The device's own C, on the desktop MicroPython: the emitter's loops, the
# second stage and what is left behind. `moy_play.guest` as the Player calls it.
GUEST = """
import sys, time
import moy_play
moy_play.watch(300)

@micropython.native
def loop():
    while True:
        pass

@micropython.native
def each():
    for i in range(1 << 29):
        pass

def swallow():
    while True:
        try:
            while True:
                pass
        except:
            pass

def ended():
    try:
        loop()
    except:
        return "went on"

def quick(a, b):
    return a + b

def boom():
    raise ValueError("own")

for fn in (loop, each, swallow):
    t = time.ticks_ms()
    try:
        moy_play.guest(5, 0, fn)
        print(fn.__name__, "RETURNED")
    except Exception as e:
        print(fn.__name__, "AS EXCEPTION", repr(e))
    except moy_play.Stuck as e:
        took = time.ticks_diff(time.ticks_ms(), t)
        print(fn.__name__, "stuck" if "ran over 1 s" in str(e) else str(e), 250 < took < 4000)
        sys.print_exception(e)
print(moy_play.guest(5, 0, ended))
for i in range(200000):         # nothing is left pending
    pass
print(moy_play.guest(5, 0, quick, 2, 3))
try:
    moy_play.guest(5, -1, boom)
except ValueError as e:
    print("ValueError", e)
print("ALIVE")
"""


def test_the_device_guest_stops_a_native_loop_and_a_swallowed_stop(tmp_path):
    import subprocess
    import unix_mp
    exe = unix_mp.require_unix_mp(why="the runaway watch over the VM")
    (tmp_path / "guest.py").write_text(GUEST)
    r = subprocess.run([exe, "guest.py"], cwd=str(tmp_path), capture_output=True,
                       text=True, timeout=60)
    out = r.stdout
    assert r.returncode == 0, "the VM died (%d): %s%s" % (r.returncode, out, r.stderr)
    for name in ("loop", "each", "swallow"):
        assert name + " stuck True" in out, out
    lines = GUEST.splitlines()
    assert 'line %d, in loop' % (lines.index("def loop():") + 2) in out \
        or 'line %d, in loop' % (lines.index("def loop():") + 3) in out, out
    assert "went on" in out and "\n5\n" in out and "ValueError own" in out, out
    assert out.endswith("ALIVE\n"), out


# A game with a world and pages, whose handler swallows the first stop: the
# abort passes the `finally`s of the page engine and of the world's step.
WORLD = """
import sys
sys.path.insert(0, %r)
import moy_play, moy_world, player, player_tree, uitree
moy_play.watch(300)
now = uitree._NOW

def hang(self):
    while True:
        try:
            while True:
                pass
        except:
            pass

def start(self):
    print("start", self.x)

class Stage:
    pass

def tick(w, fns):
    now.app, now.action, now.building = w, "tick", True
    try:
        moy_world.begin(w, 60)
        moy_world.run(fns, None)
    finally:
        now.app, now.action, now.building = None, None, False

pl = object.__new__(player.Player)
pl.pid = 5
for fn in (hang, start):
    w = moy_world.open(40, 32, 0, True, None, 160, 120, Stage())
    moy_world.kind("hero", w=8, h=14)
    moy_world.level(None, 0, 0, bytes(512))
    moy_world.on("hero", "start", None)
    moy_world.spawn("hero", 5, 6)
    try:
        moy_play.guest(5, 60, tick, w, [fn])
    except moy_play.Stuck as e:
        print("left", now.app is w)
        pl._crashed(e, "stuck")
    print("now", now.app, now.action, now.building)
"""


def test_a_world_stopped_hard_leaves_the_next_game_its_own(tmp_path):
    import subprocess
    import unix_mp
    exe = unix_mp.require_unix_mp("moy_world", why="the runaway watch over the VM", board_model=True)
    (tmp_path / "world.py").write_text(WORLD % unix_mp.runtime_tree())
    r = subprocess.run([exe, "-X", "heapsize=16m", "world.py"], cwd=str(tmp_path),
                       capture_output=True, text=True, timeout=60)
    said = [ln for ln in r.stdout.splitlines() if ln.split(" ")[0] in ("left", "now", "start")]
    assert said == ["left True", "now None None False", "start 5", "now None None False"], \
        r.stdout + r.stderr


def test_a_world_s_stuck_handler_is_ended_on_its_line(tmp_path, watch):
    from test_world2d import world_ws
    ws, drv = world_ws(tmp_path, """world.kind("hero", w=8, h=8)
def _init():
    spawn("hero", 20, 20)
    world.every(stage, 0.1, "hang")
@on(stage, "timer", "hang")
def hang(self):
    while True:
        btn(0)
""")
    p = ws.run.player
    assert p.cart_error is None, p.cart_error
    for _ in range(8):
        drv.frame(1 / 30)
    assert "stuck: " in (p.cart_error or "") and p.crash_line in (7, 8), (p.cart_error, p.crash_line)


def test_a_world_game_held_past_its_budget_plays_on(tmp_path, watch):
    """Under a page of its own and under the pause card."""
    from ws_helpers import make_drv, open_cart
    ws = build_ws(tmp_path)
    open_cart(ws, "Harpoon Pop")
    drv = make_drv(ws)
    p = ws.run.player
    for _ in range(4):
        drv.frame(1 / 30)
    drv.press("a")
    end = time.monotonic() + 2.5 * BUDGET_MS / 1000.0
    while time.monotonic() < end:
        drv.frame(1 / 30)
        time.sleep(0.01)
    assert p.cart_error is None and p.world is not None and p.game_ui.holds()
    p.pace.pause()
    time.sleep(1.5 * BUDGET_MS / 1000.0)
    drv.frame(1 / 30)
    assert p.paused_at and p.cart_error is None


def test_the_card_of_a_cart_stuck_on_the_network_names_moybyte_http(tmp_path):
    from runtime import moy_play
    ws = _py_ws(tmp_path, "Net Py", "def _update(dt):\n    pass\n")
    p = ws.run.player
    exc = moy_play.Stuck(moy_play._say("moy_chrome_stuck_net", 4000))
    p.capture_frame_error(ws, exc)
    assert p.cart_error == ("stuck: waited over 4 s for the network. Use moybyte.http, "
                            "which does not wait."), p.cart_error
    for _ in range(3):
        ws.frame(1 / 30)
    assert ws.pause.open and ws.pause.stopped
    card = types.SimpleNamespace()
    ws.pause.put(card)
    assert card.sentence.startswith("Got stuck") and "moybyte.http" in card.words, card
