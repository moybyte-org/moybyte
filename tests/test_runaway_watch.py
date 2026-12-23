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
