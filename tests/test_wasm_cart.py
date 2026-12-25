"""The compiled-cart Player path on the host (docs/history/wasm_tier_plan_2026-09.md,
phase 3): a `"runtime": "wasm"` cart through `ws.runtimes`, on the boards' own
import table (libmoy's moy_wasm.c) over WAMR built for Linux at the boards' pin.

What is pinned here:

  * the hello cart (tests/fixtures/wasm/hello.moy, WAT source assembled at
    test time -- no module is ever committed) runs from the launcher, and its
    frame is a PIXEL GOLDEN at the 320x240 row, the shell goldens' mechanism;
  * `_init`/`_update(dt)`/`_draw` run under the tick model exactly as a Lua
    cart's do;
  * a trap ends the run with no partial frame on the canvas, no crash-to-code
    and no EDIT action on its panel; quit() ends it as the cart's own choice;
  * a build without the runtime (an absent key) opens the runtime-missing panel;
  * a cart bigger than the console -- the huge fixture, past any board's PSRAM,
    or any cart past the host's configured limit -- opens the fit NOTICE by
    the boards' own footprint arithmetic, not an error panel, and a load that
    still runs out of memory gets the same notice;
  * a cart importing a name the console's table lacks -- one built for a newer
    console -- is refused before it loads with a notice naming the import, and
    one importing a name at another type -- built against an older type of
    the verb -- with the update notice, by the one comparison every tier's
    runtime uses (native/moycore/moycore_imports.h);
  * the store never reads a compiled cart's main as text, the Code tab exists
    only when the cart ships `src/`, no text write ever reaches its module, a
    copy carries the module's bytes, and the sync walk leaves it home.

The binding needs a C compiler, cmake and the pinned WAMR (runtime/
wasm_binding.py fetches it). Without them the tests that run a cart SKIP on a
bench -- and FAIL under `CI` or `MOYBYTE_REQUIRE_HOST_WASM`, where a skip would
hide the tier.
"""

import hashlib
import json
import os
import shutil
import sys
import types

import pytest

from runtime import audio_session, host_app, moycore
from tools import wasm_cart, wat
import pixel_goldens
from ws_helpers import editor_row, open_cart, settle_badges

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES = os.path.join(ROOT, "tests", "fixtures", "wasm")
HELLO = os.path.join(FIXTURES, "hello.moy")
GOLDEN_FILE = os.path.join(ROOT, "tests", "shell_goldens", "wasm_hello.json")
GOLDEN_ROW = "tdeck_320x240_fs1_dark"
UPDATE_ENV = "MOYBYTE_UPDATE_GOLDENS"
GOLDEN_FRAMES = 12
_DT = 1.0 / 30.0


def _binding_or_skip():
    from runtime import moy_wasm, wasm_binding
    if moy_wasm.available():
        return
    why = wasm_binding.why_unavailable() or "unknown"
    if os.environ.get("CI") or os.environ.get("MOYBYTE_REQUIRE_HOST_WASM") \
            or "initialise" in why:         # it built: a table WAMR refuses, unsorted say
        pytest.fail("no host wasm binding: %s" % why)
    pytest.skip("no host wasm binding: %s" % why)


def _store(tmp_path, *carts):
    """A cart store holding the seeds plus `carts` (built cart folders)."""
    root = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(root)
    for c in carts:
        c(root)
    return root


def _hello(root):
    wasm_cart.build(HELLO, os.path.join(root, "hello.moy"))


def _tier(root):
    wasm_cart.build(os.path.join(FIXTURES, "tier.moy"), os.path.join(root, "tier.moy"))


def _wat_cart(title, src, pages, **manifest):
    """A compiled cart assembled from inline WAT, as a store builder."""
    def build(root):
        d = os.path.join(root, title.lower().replace(" ", "_") + ".moy")
        os.makedirs(d)
        man = {"format": "moy-1", "title": title, "runtime": "wasm",
               "main": "main.wasm", "memory": pages}
        man.update(manifest)
        with open(os.path.join(d, "manifest.json"), "w") as f:
            json.dump(man, f)
        with open(os.path.join(d, "main.wasm"), "wb") as f:
            f.write(wat.assemble(src))
    return build


def _quiesce(ws):
    ws.pointer.visible = False
    settle_badges(ws)
    ws.toast_until = 0
    ws._egg_until = 0
    ws._confetti_until = 0
    ws.show_fps = False
    ws.perf_hud = False
    ws.perf_capture = False


def _frames(ws, n):
    for _ in range(n):
        _quiesce(ws)
        ws.mark_dirty()
        ws.frame(_DT)


def _cart(ws, title):
    return next(c for c in ws.carts.all if c["title"] == title)


# -- the run -------------------------------------------------------------------


def test_the_hello_cart_runs_from_the_launcher(tmp_path):
    _binding_or_skip()
    ws = host_app.build_workstation(_store(tmp_path, _hello))
    assert "wasm" in ws.runtimes
    open_cart(ws, "Hello Wasm")
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    assert type(ws.run.player.lua).__name__ == "WasmRun"
    _frames(ws, 30)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    assert ws.run.player.update is not None


def test_the_hello_cart_golden_at_the_320x240_row(tmp_path, request):
    """The frame the hello cart presents, hashed against committed bytes: a
    256-colour palette blit, verbs drawn over it in call order, a greeting read
    from the cart's own file. Re-baseline deliberately, as the shell goldens
    are: `MOYBYTE_UPDATE_GOLDENS=1` or `--update-goldens`."""
    _binding_or_skip()
    ws = host_app.build_workstation(_store(tmp_path, _hello))
    ws.look.set_theme_variant("dark", persist=False)
    open_cart(ws, "Hello Wasm")
    _frames(ws, GOLDEN_FRAMES)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    assert (ws.sys_canvas.w, ws.sys_canvas.h) == (320, 240)
    cv = ws.sys_canvas
    got = hashlib.sha256(bytes(cv._buf)).hexdigest()
    update = (os.environ.get(UPDATE_ENV)
              or request.config.getoption("--update-goldens", default=False))
    if update:
        with open(GOLDEN_FILE, "w") as f:
            json.dump({GOLDEN_ROW: got}, f, indent=2, sort_keys=True)
            f.write("\n")
        return
    with open(GOLDEN_FILE) as f:
        want = json.load(f)[GOLDEN_ROW]
    png = pixel_goldens.check("hello", got, want,
                              lambda: pixel_goldens.rgb565_rows(cv._buf, cv.w, cv.h),
                              cv.w, cv.h)
    assert got == want, (
        "the hello cart's frame moved (%s != %s). Re-baseline only if you can "
        "say which pixel moved and why: %s=1 .venv/bin/python -m pytest "
        "tests/test_wasm_cart.py -k golden%s"
        % (got, want, UPDATE_ENV, pixel_goldens.message([png])))


def test_the_tier_cart_frame_is_the_one_every_tier_holds(tmp_path, request):
    """The tier cart (tests/fixtures/wasm/tier.moy) draws the same frame on
    every tier: par's four bands into a 565 frame, blit565, then `read`'s and
    `cfg`'s text and a circle over it. This is the host's side of its golden
    (tests/tier_frame.py); tests/test_web_wasm_e2e.py holds the browser's
    canvas to the same digest. Re-baseline as the hello golden is."""
    import tier_frame
    import device_canvas as dc
    _binding_or_skip()
    ws = host_app.build_workstation(_store(tmp_path, _tier))
    open_cart(ws, "Tier Wasm")
    _frames(ws, GOLDEN_FRAMES)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    cv = ws.sys_canvas
    assert (cv.w, cv.h) == (tier_frame.W, tier_frame.H)
    swapped = dc.PAL565_WIRE is not dc.PAL565
    got = tier_frame.digest(tier_frame.from_canvas(cv._buf, swapped))
    if os.environ.get(UPDATE_ENV) or request.config.getoption("--update-goldens",
                                                              default=False):
        tier_frame.GOLDEN.write_text(json.dumps({tier_frame.ROW: got}, indent=2,
                                                sort_keys=True) + "\n")
        return
    want = tier_frame.golden()
    png = pixel_goldens.check(
        "tier", got, want,
        lambda: pixel_goldens.rgb565_rows(cv._buf, cv.w, cv.h, big_endian=swapped),
        cv.w, cv.h)
    assert got == want, (
        "the tier cart's frame moved. Re-baseline only if you can say which "
        "pixel moved and why: %s=1 .venv/bin/python -m pytest "
        "tests/test_wasm_cart.py -k tier%s" % (UPDATE_ENV, pixel_goldens.message([png])))


def test_the_tier_cart_streams_and_traps_on_the_host(tmp_path):
    """Its other two halves: every _update fills the stream's room through
    `snd`, which the host's output drains, and button A traps -- the run ends
    on the error panel with no EDIT, as every compiled cart's trap does."""
    _binding_or_skip()
    ws = host_app.build_workstation(_store(tmp_path, _tier))
    open_cart(ws, "Tier Wasm")
    _frames(ws, 10)
    queued, played, _starved, room = moycore.snd_counts()[:4]
    assert queued > 0 and played > 0 and queued - played + room == 2048
    ws.input.set_held("a", True)
    for _ in range(3):
        ws.input.begin_frame()
        ws.mark_dirty()
        ws.frame(_DT)
    assert "unreachable" in (ws.run.player.cart_error or ""), ws.run.player.cart_error


# A cart that counts its hooks into pmem: slot 0 the _init calls, 1 the
# _update calls, 2 the _draw calls, 3 the last dt in microseconds.
COUNTER = """
(module
  (import "moy" "pmem" (func $pmem (param i32 i32 i32) (result i32)))
  (memory (export "memory") 1 1)
  (func $bump (param $s i32)
    (drop (call $pmem (local.get $s)
      (i32.add (call $pmem (local.get $s) (i32.const 0) (i32.const 0))
               (i32.const 1))
      (i32.const 1))))
  (func (export "_init") (call $bump (i32.const 0)))
  (func (export "_update") (param $dt f32)
    (call $bump (i32.const 1))
    (drop (call $pmem (i32.const 3)
      (i32.trunc_f32_s (f32.mul (local.get $dt) (f32.const 1000000)))
      (i32.const 1))))
  (func (export "_draw") (call $bump (i32.const 2))))
"""


def _pmem(ws):
    return ws.run.player.lua.pmem_cells()


def test_the_hooks_run_under_the_tick_model(tmp_path):
    """A 30Hz cart on a 60Hz loop: `_update` at the cart's rate with `dt` its
    period, `_draw` on the scheduler's divisor -- the Lua tier's contract."""
    _binding_or_skip()
    ws = host_app.build_workstation(_store(
        tmp_path, _wat_cart("Counter", COUNTER, 1)))
    open_cart(ws, "Counter")
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    for _ in range(60):
        ws.frame(1.0 / 60.0)
    got = _pmem(ws)
    assert got[0] == 1, got[:4]
    assert 29 <= got[1] <= 31, got[:4]           # one second at 30 ticks
    assert 1 <= got[2] <= got[1], got[:4]
    assert abs(got[3] - 33333) <= 1, got[3]      # dt is the tick's period


# A cart whose pmem slot 0 is the players its _init was told, wasm and Lua.
SEATED = """
(module
  (import "moy" "pmem" (func $pmem (param i32 i32 i32) (result i32)))
  (import "moy" "players" (func $players (result i32)))
  (memory (export "memory") 1 1)
  (func (export "_init")
    (drop (call $pmem (i32.const 0) (call $players) (i32.const 1))))
  (func (export "_update") (param $dt f32))
  (func (export "_draw")))
"""


def _seated_lua(root):
    d = os.path.join(root, "seated_lua.moy")
    os.makedirs(d)
    with open(os.path.join(d, "manifest.json"), "w") as f:
        json.dump({"format": "moy-1", "title": "Seated Lua", "runtime": "lua",
                   "main": "main.lua"}, f)
    with open(os.path.join(d, "main.lua"), "w") as f:
        f.write("function _init() pmem(0, players()) end\n"
                "function _update(dt) end\nfunction _draw() end\n")


@pytest.mark.parametrize("title", ("Seated", "Seated Lua"))
@pytest.mark.parametrize("match", (False, True))
def test_a_cart_s_init_is_told_its_players(tmp_path, monkeypatch, title, match):
    """A compiled module asks in its _init whether it plays a match, and the
    first frame's count comes after it."""
    _binding_or_skip()
    ws = host_app.build_workstation(_store(
        tmp_path, _wat_cart("Seated", SEATED, 1), _seated_lua))
    if match:
        monkeypatch.setattr(ws.input.players, "count", lambda: 2)
    open_cart(ws, title)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    assert _pmem(ws)[0] == (2 if match else 1)


# A cart that counts, in pmem slot 0, the ticks it saw "right" held.
RIGHTS = """
(module
  (import "moy" "pmem" (func $pmem (param i32 i32 i32) (result i32)))
  (import "moy" "btn" (func $btn (param i32 i32) (result i32)))
  (memory (export "memory") 1 1)
  (func (export "_init"))
  (func (export "_draw"))
  (func (export "_update") (param $dt f32)
    (if (call $btn (i32.const 1) (i32.const 0))
      (then (drop (call $pmem (i32.const 0)
        (i32.add (call $pmem (i32.const 0) (i32.const 0) (i32.const 0)) (i32.const 1))
        (i32.const 1)))))))
"""


def test_held_aside_it_reads_no_buttons(tmp_path):
    """A run held aside (runtime/shell/procs.py) is muted, as the board's
    wasm and Lua runs are: its ticks see no buttons until it is given back."""
    _binding_or_skip()
    ws = host_app.build_workstation(_store(tmp_path, _wat_cart("Rights", RIGHTS, 1)))
    open_cart(ws, "Rights")
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    run = ws.run.player.lua
    src = ws.input.source("kbd")
    src.set_button("right", True)
    run.mute(True)
    for _ in range(10):
        ws.input.begin_frame()
        ws.frame(_DT)
    assert _pmem(ws)[0] == 0
    run.mute(False)
    for _ in range(10):
        ws.input.begin_frame()
        ws.frame(_DT)
    assert _pmem(ws)[0] > 0


# A cart that writes time() into pmem slot 0 every _update.
CLOCK = """
(module
  (import "moy" "time" (func $time (result i32)))
  (import "moy" "pmem" (func $pmem (param i32 i32 i32) (result i32)))
  (memory (export "memory") 1 1)
  (func (export "_init"))
  (func (export "_update") (param f32)
    (drop (call $pmem (i32.const 0) (call $time) (i32.const 1))))
  (func (export "_draw")))
"""


def test_a_compiled_carts_time_is_the_players_cart_clock(tmp_path):
    """time() through the Player is milliseconds since the kernel's Player
    launched the run (moy_play.c fills the snapshot's clock), as on a board:
    it moves with the wall clock between frames. It read 0 plus the tick's
    own milliseconds until the host filled it, and Doom's game clock never
    left its first tic."""
    import time as _time
    _binding_or_skip()
    ws = host_app.build_workstation(_store(
        tmp_path, _wat_cart("Clock", CLOCK, 1)))
    open_cart(ws, "Clock")
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    assert ws.run.player.play is not None, "the run's frame is not the kernel's Player's"
    ws.frame(_DT)
    t0 = _pmem(ws)[0]
    _time.sleep(0.2)
    ws.frame(_DT)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    t1 = _pmem(ws)[0]
    assert 150 <= t1 - t0 < 2000, (t0, t1)


TRAP_IN_DRAW = """
(module
  (import "moy" "cls" (func $cls (param i32)))
  (memory (export "memory") 1 1)
  (global $n (mut i32) (i32.const 0))
  (func (export "_init"))
  (func (export "_update") (param f32)
    (global.set $n (i32.add (global.get $n) (i32.const 1))))
  (func (export "_draw")
    (call $cls (i32.const 8))
    (if (i32.gt_s (global.get $n) (i32.const 3)) (then unreachable))))
"""


def test_a_trap_ends_the_run_with_no_partial_frame_and_no_edit(tmp_path):
    _binding_or_skip()
    ws = host_app.build_workstation(_store(
        tmp_path, _wat_cart("Trapper", TRAP_IN_DRAW, 1)))
    open_cart(ws, "Trapper")
    assert ws.run.player.cart_error is None
    _frames(ws, 3)
    red = ws.run.canvas._wire[8]
    assert ws.run.canvas._buf[0] | ws.run.canvas._buf[1] << 8 == red
    _frames(ws, 3)
    err = ws.run.player.cart_error
    assert err and "unreachable" in err, err
    # The run is over and never called again; the kid stays on the panel --
    # no throw into the Code tab, no line to mark.
    assert ws.run.player.update is None and ws.run.player.draw is None
    assert ws.run.player.crash_line is None and ws.run.player.crash_file is None
    assert not ws.wm.top_is("menu"), "a trap threw into the Editor"
    # No partial frame: the red _draw that trapped is gone from the canvas;
    # what the panel does not cover is black.
    w = ws.run.canvas.w
    corner = (ws.run.canvas.h - 1) * w
    px = ws.run.canvas._buf[2 * corner] | ws.run.canvas._buf[2 * corner + 1] << 8
    assert px == ws.run.canvas._wire[0], hex(px)
    # The stop card offers no See why for a compiled cart: Restart and Home,
    # and the trap's text under Details (no src/, so no See the code).
    assert ws.pause.open and ws.pause.stopped
    assert ws.pause.rows == (ws.pause.RESTART, ws.pause.HOME, ws.pause.DETAILS)


def test_a_trap_in_init_is_the_carts_error_and_init_runs_once(tmp_path):
    """Deep Init recurses without end in _init: the run ends on the stop card
    with the engine's stack overflow as the cart's error, and its written
    file "inits" -- one more at every _init -- reads 1: nothing ran the cart
    a second time. The hello cart runs after it."""
    _binding_or_skip()

    def _deep(root):
        wasm_cart.build(os.path.join(FIXTURES, "deep_init.moy"),
                        os.path.join(root, "deep_init.moy"))
    root = _store(tmp_path, _deep, _hello)
    ws = host_app.build_workstation(root)
    open_cart(ws, "Deep Init")
    _frames(ws, 3)
    err = ws.run.player.cart_error
    assert err and "stack overflow" in err, err
    assert ws.pause.open and ws.pause.stopped
    with open(os.path.join(os.path.dirname(root), "apps", "deep_init", "inits"),
              "rb") as f:
        assert f.read() == b"\x01"
    ws.run.player.release_world()
    open_cart(ws, "Hello Wasm")
    _frames(ws, 3)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error


# A cart that keeps the console's sample queue full: every _update asks for
# the room and fills it from a 441 Hz square wave, counting what the console
# took into pmem slot 0.
TONE = """
(module
  (import "moy" "snd" (func $snd (param i32 i32) (result i32)))
  (import "moy" "pmem" (func $pmem (param i32 i32 i32) (result i32)))
  (memory (export "memory") 1 1)
  (global $sent (mut i32) (i32.const 0))
  (func (export "_init") (local $i i32)
    (block $done
      (loop $each
        (br_if $done (i32.ge_u (local.get $i) (i32.const 2048)))
        (i32.store16 offset=1024 (i32.shl (local.get $i) (i32.const 1))
          (select (i32.const 8000) (i32.const -8000)
                  (i32.lt_u (i32.rem_u (local.get $i) (i32.const 50)) (i32.const 25))))
        (local.set $i (i32.add (local.get $i) (i32.const 1)))
        (br $each))))
  (func (export "_update") (param f32)
    (global.set $sent (i32.add (global.get $sent)
      (call $snd (i32.const 1024) (call $snd (i32.const 0) (i32.const 0)))))
    (drop (call $pmem (i32.const 0) (global.get $sent) (i32.const 1))))
  (func (export "_draw")))
"""


def test_a_carts_samples_reach_the_audio_output_at_the_rate(tmp_path):
    """snd on the host: the cart fills the room each tick, the console's audio
    pull mixes the stream into every block it renders, and over ten seconds
    of frames the output takes 22050 frames a second of it -- what the
    cart queued is what played plus what is still queued, nothing starved
    once the stream began, and the blocks carry the tone."""
    _binding_or_skip()
    ws = host_app.build_workstation(_store(
        tmp_path, _wat_cart("Tone", TONE, 1)))
    open_cart(ws, "Tone")
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    assert ws.audio_out.streams, "the run's stream is not in the mix"
    _frames(ws, 300)
    queued, played, starved, room = moycore.snd_counts()
    assert _pmem(ws)[0] == queued
    assert queued - played == 2048 - room
    assert starved == 0
    # The host renders at the engine's own rate, so the stream is resampled,
    # and the resampler holds the stream's next frame in hand.
    assert 22050 * 10 - 2 <= played <= 22050 * 10, played
    pcm = ws.audio_out.last_pcm
    peak = max(abs(int.from_bytes(pcm[i:i + 2], "little", signed=True))
               for i in range(0, len(pcm), 2))
    assert peak == 8000 * audio_session.console_volume() // 7, peak


def _peak(pcm):
    return max(abs(v) for v in memoryview(pcm).cast("h"))


def test_every_open_compiled_run_plays_in_the_mix_and_a_close_leaves_the_others(tmp_path):
    """Two compiled runs open: each `snd` queues into its own stream, the
    console's mix adds both (the tone at twice its level), and closing one
    leaves the other's stream playing alone; the last close empties the
    speaker."""
    _binding_or_skip()
    root = _store(tmp_path, _wat_cart("Tone", TONE, 1))
    path = os.path.join(root, "tone.moy")
    sp, was = audio_session.PcmPump(), moycore._SPEAKER[0]
    moycore.speaker(sp)
    hs = []
    try:
        for _ in range(2):
            hs.append(moycore.run_begin(bytearray(320 * 240 * 2), 320, 240, None, None,
                                        None, 0, 0, None, None, None, None, None, False))
            assert moycore.wasm_open(path, "main.wasm", 1, None, None, False, False,
                                     None, 0, None, None, 0) is None
        a, b = (moycore._RUNS[h].run for h in hs)
        assert sp.streams == [a, b]
        for h, r in zip(hs, (a, b)):
            assert moycore.use(h)
            assert r.tick(_DT) is None
            assert r.snd_counts()[0] == 2048, "a run's snd did not reach its own ring"
        single = 8000 * audio_session.console_volume() // 7
        assert abs(_peak(sp.block(512)) - 2 * single) <= 2, "both runs are not in the mix"
        assert a.snd_counts()[1] > 0 and b.snd_counts()[1] > 0
        assert moycore.use(hs[0])
        moycore.close()
        assert sp.streams == [b]
        played = b.snd_counts()[1]
        assert abs(_peak(sp.block(512)) - single) <= 1
        assert b.snd_counts()[1] > played, "the open run stopped playing"
        assert moycore.use(hs[1])
        moycore.close()
        assert sp.streams == []
    finally:
        for h in hs:
            if moycore.use(h):
                moycore.close()
        moycore.speaker(was)


QUITTER = """
(module
  (import "moy" "quit" (func $quit))
  (import "moy" "cls" (func $cls (param i32)))
  (memory (export "memory") 1 1)
  (func (export "_init"))
  (func (export "_update") (param f32) (call $quit) (call $cls (i32.const 8)))
  (func (export "_draw") (call $cls (i32.const 9))))
"""


def test_a_folder_reads_as_a_missing_file(tmp_path):
    """`read` of a name that is a folder in the cart -- the cart's own src/ --
    reads nothing and sizes 0, as a missing file does, where stdio would open
    the folder on Linux and answer its size query with garbage. A file beside
    it still reads."""
    _binding_or_skip()

    def _readdir(root):
        wasm_cart.build(os.path.join(FIXTURES, "readdir.moy"),
                        os.path.join(root, "readdir.moy"))
    root = _store(tmp_path, _readdir)
    ws = host_app.build_workstation(root)
    open_cart(ws, "Read Dir Wasm")
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    size = os.path.getsize(os.path.join(root, "readdir.moy", "manifest.json"))
    assert _pmem(ws)[:3] == [0, 0, size], _pmem(ws)[:3]


def _files(root):
    wasm_cart.build(os.path.join(FIXTURES, "wasm_files.moy"),
                    os.path.join(root, "wasm_files.moy"))


def _written(root):
    """The Files Wasm cart's written folder, beside the carts store."""
    d = os.path.join(os.path.dirname(root), "apps", "wasm_files")
    return sorted(os.listdir(d)) if os.path.isdir(d) else []


def test_a_carts_written_files_outlive_a_restart(tmp_path):
    """Files Wasm checks itself over two turns (its src/main.wat says what):
    the first writes over a shipped default, keeps "Case" and "case" apart and
    lists what it wrote with what it shipped; the second, on a console started
    afresh over the same store, finds all of it and erases it, so the third is
    a first again. The files live beside the carts store, under the names
    moy-spec's libmoy/port/moy_files.c gives them, and the cart's folder is
    never written but for its pmem (pmem.bin, the run's own save)."""
    _binding_or_skip()
    root = _store(tmp_path, _files)
    folder = os.path.join(root, "wasm_files.moy")
    shipped = sorted(os.listdir(folder))
    for turn in (1, 2, 1):
        ws = host_app.build_workstation(root)
        open_cart(ws, "Files Wasm")
        assert ws.run.player.cart_error is None, ws.run.player.cart_error
        assert _pmem(ws)[:4] == [turn, 0, 0, 4], _pmem(ws)[:4]
        ws.run.player.release_world()
        if turn == 1:
            assert _written(root) == ["options.cfg", "saves%2f%43ase.sav",
                                      "saves%2fcase.sav", "saves%2fslot1.sav"]
        else:
            assert _written(root) == []
        assert sorted(set(os.listdir(folder)) - {"pmem.bin"}) == shipped


def test_a_write_cut_short_leaves_the_last_whole_copy(tmp_path):
    """A power loss mid-write leaves "<key>~part" (torn) or "<key>~done"
    (whole, not yet in place): the next session drops the first and puts the
    second in place, and only whole copies are ever read."""
    from runtime import moy_play
    cart = tmp_path / "carts" / "wasm_files.moy"
    cart.mkdir(parents=True)
    d = tmp_path / "apps" / "wasm_files"
    d.mkdir(parents=True)
    (d / "options.cfg").write_bytes(b"old")
    (d / "options.cfg~done").write_bytes(b"new")
    (d / "saves%2fslot1.sav~part").write_bytes(b"to")
    f = moy_play.Files(str(cart))
    assert sorted(os.listdir(d)) == ["options.cfg"]
    assert f.read(b"options.cfg", 0, 16) == b"new"
    assert f.read(b"saves/slot1.sav", 0, 0) is None
    assert f.write(b"saves/slot1.sav", b"whole") == 0
    assert sorted(os.listdir(d)) == ["options.cfg", "saves%2fslot1.sav"]
    assert f.name(b"saves/", 0) == b"saves/slot1.sav" and f.name(b"saves/", 1) is None
    assert f.erase(b"saves/slot1.sav") == 0 and f.erase(b"saves/slot1.sav") == -1
    f.close()


def test_the_key_is_the_desktop_players(tmp_path):
    """One rule names a written file on every host: moy-spec's
    libmoy/port/moy_files.c, whose own test pins these same names."""
    from runtime import cart_files, moy_play
    for path, want in ((b"saves/slot1.sav", "saves%2fslot1.sav"),
                       (b"saves/Case.sav", "saves%2f%43ase.sav"),
                       (b".hidden", "%2ehidden"), (b"trail.", "trail%2e"),
                       (b"a b%c~d", "a%20b%25c%7ed"), (b"con.cfg", "%63on.cfg"),
                       (b"com1", "%63om1"), (b"console.cfg", "console.cfg")):
        assert cart_files.key(path) == want
        assert moy_play.files_path_of(want) == path
    assert moy_play.files_path_of("x~done") is None


def test_par_leaves_what_running_the_items_in_order_leaves(tmp_path):
    """The Par Wasm fixture checks itself every frame: par's eight items,
    each on the stack the rule gives it, against the same eight called one
    after another -- no byte differs, every item saw its own stack pointer
    and the caller's came back. The host runs par's items in order; the
    boards' suites run the same fixture across their cores."""
    _binding_or_skip()

    def _par(root):
        wasm_cart.build(os.path.join(FIXTURES, "par.moy"), os.path.join(root, "par.moy"))
    ws = host_app.build_workstation(_store(tmp_path, _par))
    open_cart(ws, "Par Wasm")
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    _frames(ws, 5)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    diff, frames, bad_sp, bad_caller = _pmem(ws)[:4]
    assert frames >= 3 and (diff, bad_sp, bad_caller) == (0, 0, 0), _pmem(ws)[:5]


def test_quit_ends_the_cart_as_its_own_choice(tmp_path):
    _binding_or_skip()
    ws = host_app.build_workstation(_store(
        tmp_path, _wat_cart("Quitter", QUITTER, 1)))
    open_cart(ws, "Quitter")
    _frames(ws, 2)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    assert ws.wm.top_is("launcher"), "quit() did not return to the caller"


def test_a_memory_the_manifest_does_not_declare_is_refused(tmp_path):
    _binding_or_skip()
    ws = host_app.build_workstation(_store(
        tmp_path, _wat_cart("Liar", COUNTER, 2)))
    open_cart(ws, "Liar")
    err = ws.run.player.cart_error or ""
    assert "refused" in err and "manifest declares 2" in err, err


def test_a_build_without_the_runtime_opens_the_runtime_missing_panel(tmp_path):
    """The host side of "a build without the module": the wasm key absent
    from `ws.runtimes`, which is what a board image without moy_wasm and a
    host without a compiler both are. The panel, never a hang."""
    ws = host_app.build_workstation(_store(tmp_path, _hello))
    ws.runtimes.pop("wasm", None)
    open_cart(ws, "Hello Wasm")
    p = ws.run.player
    en = json.load(open(os.path.join(ROOT, "native", "moy_spine", "strings", "en.json")))
    assert p.notice == en["strings"]["say.runtime_text"]      # a kid's words first
    assert p.notice_title == en["strings"]["say.runtime"]
    assert p.notice_detail == "needs the wasm runtime (not in this build)"
    assert ws.pause.rows[-1] == ws.pause.DETAILS               # ...the cause under Details
    assert not ws.wm.top_is("menu")
    _frames(ws, 2)                                # the panel frame must not raise


# -- the store -------------------------------------------------------------------


def test_the_store_never_reads_the_module_as_text(tmp_path):
    root = _store(tmp_path, _hello)
    cart = host_app.moy_carts.load(os.path.join(root, "hello.moy"))
    assert cart["runtime"] == "wasm" and cart["main"] == "main.wasm"
    assert cart["src"] == ""
    assert cart["memory"] == 3
    # its source is src/, and that is its code
    assert host_app.moy_carts.cart_sources(cart) == ["src/main.wat"]
    assert "(module" in host_app.moy_carts.source_text(cart)
    # a catalogue entry still requires the module to exist
    os.remove(os.path.join(root, "hello.moy", "main.wasm"))
    assert host_app.moy_carts.entry(os.path.join(root, "hello.moy")) is None


def test_no_text_write_reaches_the_module(tmp_path):
    root = _store(tmp_path, _hello)
    path = os.path.join(root, "hello.moy")
    cart = host_app.moy_carts.load(path)
    before = open(os.path.join(path, "main.wasm"), "rb").read()
    src = open(os.path.join(path, "src", "main.wat")).read()
    status, _ = host_app.moy_carts.save_code(cart, ";; edited\n")
    assert status == host_app.moy_carts.SAVE_BAD_SYNTAX       # Play would never run it
    assert open(os.path.join(path, "src", "main.wat")).read() == src
    status, _ = host_app.moy_carts.save_code(cart, "x", name="main.wasm")
    assert status == host_app.moy_carts.SAVE_BAD_SYNTAX
    assert open(os.path.join(path, "main.wasm"), "rb").read() == before


def test_the_code_tab_is_absent_unless_the_cart_ships_src(tmp_path):
    ws = host_app.build_workstation(_store(
        tmp_path, _hello, _wat_cart("Bare", COUNTER, 1)))
    ws.open_in_editor(_cart(ws, "Bare"))
    assert ws.text.code_sources() == []
    assert ws.editor_app.tab != "code"
    ws.text.set_menu_view("code")
    assert ws.editor_app.tab == "cards", "a Code tab over no code"
    assert "code" not in editor_row(ws)
    ws.open_in_editor(_cart(ws, "Hello Wasm"))
    assert ws.text.code_sources() == ["src/main.wat"]
    ws.text.set_menu_view("code")
    assert ws.editor_app.tab == "code"
    assert ws.text.code_file_name() == "src/main.wat"
    assert "(module" in ws.editor.text()


def test_a_copy_carries_the_module_bytes(tmp_path):
    root = _store(tmp_path, _hello)
    cart = host_app.moy_carts.load(os.path.join(root, "hello.moy"))
    dup = host_app.moy_carts.duplicate(cart, root)
    assert dup is not None and dup["runtime"] == "wasm" and dup["memory"] == 3
    a = open(os.path.join(cart["path"], "main.wasm"), "rb").read()
    b = open(os.path.join(dup["path"], "main.wasm"), "rb").read()
    assert a == b
    assert host_app.moy_carts.cart_sources(dup) == ["src/main.wat"]


def test_a_copy_the_store_has_no_room_for_leaves_no_half_cart(tmp_path, monkeypatch):
    """A module is the biggest file a cart carries, and a card that fills
    while it is copied must not leave a folder the shelf would list and the
    Player could never run: the copy goes, and the shell says CAN'T COPY."""
    root = _store(tmp_path, _hello)
    ws = host_app.build_workstation(root)
    before = sorted(os.listdir(root))

    def _full(src, dst, chunk=4096):
        with open(dst, "wb") as f:
            f.write(b"\0" * 100)
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(host_app.moy_carts, "_copy_bytes", _full)
    ws.carts.dup(next(c for c in ws.carts.all if c.get("title") == "Hello Wasm"))
    assert sorted(os.listdir(root)) == before
    assert not any(c["title"] == "Hello Wasm copy" for c in ws.carts.all)
    assert ws.notice_up == ("Can't copy", "No room left: delete a cart first", "warn")


def test_the_sync_walk_leaves_the_module_home(tmp_path):
    """The sync RPC declines binary files, so a compiled cart's module never
    crosses (runtime/carts/moy_sync.py says so): its manifest and text do."""
    from runtime import moy_sync_watch
    root = _store(tmp_path, _hello)
    path = os.path.join(root, "hello.moy")
    assert moy_sync_watch._read_text(os.path.join(path, "main.wasm")) is None
    assert moy_sync_watch._read_text(os.path.join(path, "manifest.json")) is not None


# -- a cart this console cannot fit ---------------------------------------------
#
# native/moy_wasm/README.md: a cart above the floor is allowed, and a
# console that cannot fit it refuses at launch with a plain notice -- never an
# error panel, never a crash. The host refuses by its configured limit
# (moy_wasm.MEMORY_LIMIT) with the boards' own footprint arithmetic.

HUGE = os.path.join(FIXTURES, "huge.moy")


def _huge(root):
    wasm_cart.build(HUGE, os.path.join(root, "huge.moy"))


def _px(cv, x, y):
    i = 2 * (y * cv.w + x)
    return cv._buf[i] | cv._buf[i + 1] << 8


def test_the_footprint_is_the_boards_own_arithmetic():
    """wasm_binding.footprint is native/moy_wasm/moy_wasm_footprint.h
    compiled into the host binding -- the header the boards' engine allocates
    by -- so a host and a board refuse by the same numbers. Pinned here
    against the rule the header states: the file's block (the linear
    memory's, TLSF's rounding and the mapping's header on top, never smaller
    than the file), the pool (256 KB and a quarter of the module), the module
    itself and the 16 KB run stack; the block is the largest of those as the
    heap must find it free."""
    _binding_or_skip()
    from runtime import wasm_binding

    def heap(n):
        return n + n // 32 + 1024

    for memory, module in ((3 * 65536, 4000), (26 * 65536, 1000774),
                           (0, 5000), (65536, 3000000), (640 * 65536, 103)):
        total, block = wasm_binding.footprint(memory, module)
        file_block = max(heap(memory) if memory else 0, module)
        pool = 256 * 1024 + module // 4
        assert total == file_block + pool + module + 16 * 1024, (memory, module)
        assert block == heap(max(file_block, pool, module)), (memory, module)


_PAGED_SHIM = r"""
#include "moy_wasm_footprint.h"
uint64_t paged(uint64_t m, uint64_t n, int interp, uint64_t from)
{ return moy_wasm_paged(m, n, interp != 0, from); }
uint64_t usable(uint64_t f, uint64_t room, uint64_t t, uint64_t p, uint64_t b)
{ return moy_wasm_usable(f, room, t, p, b); }
void fp(uint64_t m, uint64_t n, uint64_t from, uint64_t *t, uint64_t *b)
{ moy_wasm_footprint(m, n, from, t, b); }
void ifp(uint64_t m, uint64_t n, uint64_t from, uint64_t *t, uint64_t *b)
{ moy_wasm_interp_footprint(m, n, from, t, b); }
uint64_t ufree(uint64_t m, uint64_t n, int interp, uint64_t from, uint64_t f, uint64_t room)
{ return moy_wasm_usable_free(m, n, interp != 0, from, f, room); }
"""


def test_on_a_board_with_pages_only_the_text_needs_one_piece(tmp_path):
    """Where blocks of 256 KB or more are PSRAM pages (moy_pages.h), the
    module file (read into its own size, the linear memory taking no block
    back), the pool and the linear memory need no one free block: the fit
    check's block is the loader's text, the module's size. The total is
    the same as without pages, and a smaller memory, with the file block it
    takes back, is still one piece."""
    import ctypes
    from runtime.host import native_build
    (tmp_path / "fp_shim.c").write_text(_PAGED_SHIM)
    part = native_build.Part("fp", ["fp_shim.c", "moy_wasm_footprint.h"],
                             [str(tmp_path), os.path.join(ROOT, "native", "moy_wasm")])
    path = native_build.build_parts("fp", [part], str(tmp_path / "build"))
    if path is None:
        pytest.skip(native_build.explain_no_cc())
    U64, P64 = ctypes.c_uint64, ctypes.POINTER(ctypes.c_uint64)
    lib = native_build.load_cdll(path, (("fp", [U64, U64, U64, P64, P64], None),
                                        ("ifp", [U64, U64, U64, P64, P64], None),
                                        ("paged", [U64, U64, ctypes.c_int, U64], U64),
                                        ("usable", [U64] * 5, U64),
                                        ("ufree", [U64, U64, ctypes.c_int, U64, U64, U64],
                                         U64)))

    def call(fn, memory, module, pages_from):
        t, b = ctypes.c_uint64(), ctypes.c_uint64()
        fn(memory, module, pages_from, ctypes.byref(t), ctypes.byref(b))
        return t.value, b.value

    def heap(n):
        return n + n // 32 + 1024

    paged = 256 * 1024
    doom = (30 * 65536, 737565)                   # Doom's memory and P4 module
    flat = call(lib.fp, *doom, 0)
    assert flat[1] == heap(heap(30 * 65536))      # the file's block, the memory's size
    total, block = call(lib.fp, *doom, paged)
    assert (total, block) == (flat[0], heap(737565))
    small = (2 * 65536, 4000)                     # a memory under 256 KB is one piece,
    total, block = call(lib.fp, *small, paged)    # and so is the file it takes back
    assert (total, block) == (call(lib.fp, *small, 0)[0], heap(heap(2 * 65536)))
    total, block = call(lib.ifp, *doom, paged)
    assert total == call(lib.ifp, *doom, 0)[0]
    assert block == 0       # file, memory and pool pages: the pool, with its two stacks, is past a page


    # What of the peak is pages, and the free a load can count on: a heap
    # in pieces too small for pages reads as less free than it holds.
    pool = 256 * 1024 + 737565 // 4
    assert lib.paged(*doom, 0, paged) == pool + 30 * 65536     # the memory outlasts the file
    assert lib.paged(*doom, 0, 0) == 0
    assert lib.paged(*doom, 1, paged) == (737565 + 30 * 65536  # file, memory and the pool,
                                          + 32 * 1024 + 2 * 64 * 1024 + 737565 // 6)  # past a page with its stacks
    total, block = call(lib.fp, *doom, paged)
    p = lib.paged(*doom, 0, paged)
    mb = 1024 * 1024
    assert lib.usable(9 * mb, 0, total, 0, block) == 9 * mb    # nothing paged: the free total
    assert lib.usable(9 * mb, 8 * mb, total, p, block) > total     # room to spare: it fits
    tight = lib.usable(4 * mb, 2 * mb, total, p, block)
    assert tight == 2 * mb - block - 2 * 65536 + total - p and tight < total
    # the one answer both fit checks read is that, over the load's own shape
    assert lib.ufree(*doom, 0, paged, 4 * mb, 2 * mb) == tight
    assert lib.ufree(*doom, 0, 0, 4 * mb, 2 * mb) == 4 * mb       # no window: the free
    total, block = call(lib.ifp, *doom, paged)
    assert lib.ufree(*doom, 1, paged, 4 * mb, 2 * mb) == lib.usable(
        4 * mb, 2 * mb, total, lib.paged(*doom, 1, paged), block)


def test_the_engine_and_the_host_twin_share_one_statement_of_the_rule():
    """Routing, not arithmetic: the pool and the stack are defined once, in
    the header both tiers compile, and the engine reads its file block from
    it rather than restating the formula."""
    native = os.path.join(ROOT, "native")
    defs = []
    for dirpath, _dirs, names in os.walk(native):
        parts = os.path.relpath(dirpath, native).split(os.sep)
        if "wamr" in parts or ".staged" in parts:
            continue
        for name in names:
            if name.endswith((".c", ".h")):
                text = open(os.path.join(dirpath, name), encoding="utf-8").read()
                if "#define MOY_WASM_POOL_SHARE" in text:
                    defs.append(name)
    assert defs == ["moy_wasm_footprint.h"], defs
    engine = open(os.path.join(native, "moy_wasm", "modmoy_wasm.c"),
                  encoding="utf-8").read()
    assert "moy_wasm_file_block(" in engine and "hold / 32" not in engine
    host = open(os.path.join(ROOT, "runtime", "host", "moyhost_wasm.c"),
                encoding="utf-8").read()
    assert '#include "moy_wasm_footprint.h"' in host
    # What a load can count on is one answer too: the kernel's VM-stop
    # verdict, the engine's usable() the Player reads, and the host twin
    # each ask moy_wasm_usable_free, and none composes its own.
    stop = open(os.path.join(native, "moy_play", "moy_play_stop.c"), encoding="utf-8").read()
    for text in (engine, host, stop):
        assert "moy_wasm_usable_free(" in text
        assert "moy_wasm_usable(" not in text and "moy_wasm_paged(" not in text


def test_a_cart_bigger_than_the_console_opens_the_notice_not_an_error(tmp_path):
    """The huge fixture declares 40 MB, more than any board has: refused
    before it loads, naming the cart, what it needs and what this console has
    free, on the Player's panel drawn as a notice -- no error title, no EDIT,
    the same way out -- and the console runs the next cart as before."""
    _binding_or_skip()
    from runtime import player
    from runtime.dev_channel import _remote_state
    ws = host_app.build_workstation(_store(tmp_path, _huge, _hello))
    open_cart(ws, "Huge Wasm")
    p = ws.run.player
    assert p.notice is not None and p.notice == p.cart_error
    # The host always interprets (there is no AOT tier on it), so this is the
    # interpreted rule's number: the module file is never reused for the
    # linear memory, so a 40 MB declaration holds two ~41 MB blocks at once.
    assert p.notice == ("Huge Wasm needs 82.7 MB of memory to run. This console has "
                        "32.0 MB free. Restarting the console might free "
                        "enough."), p.notice
    assert p.lua is None and p.update is None and p.draw is None
    assert not ws.wm.top_is("menu"), "a notice threw into the Editor"
    _frames(ws, 3)
    # the stop card says so over the screen it was asked from, Home its one row
    assert ws.pause.open and ws.pause.stopped and ws.pause.rows == (ws.pause.HOME,)
    assert p.notice_title == "Too big for this console."
    st = _remote_state(ws)
    assert st["notice"] == p.notice and st["cart_error"] is None
    ws.spine.exit_to_caller()
    open_cart(ws, "Hello Wasm")
    assert ws.run.player.cart_error is None and ws.run.player.notice is None
    _frames(ws, 3)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error


def test_the_hosts_configured_limit_is_what_it_refuses_by(tmp_path, monkeypatch):
    """The host twin behaves as a board does: a cart whose footprint is over
    MEMORY_LIMIT gets the notice, and the same cart under it runs."""
    _binding_or_skip()
    from runtime import moy_wasm
    ws = host_app.build_workstation(_store(tmp_path, _hello))
    monkeypatch.setattr(moy_wasm, "MEMORY_LIMIT", 300 * 1024)
    open_cart(ws, "Hello Wasm")
    assert ws.run.player.notice == ("Hello Wasm needs 0.6 MB of memory to run. This "
                                "console has 0.2 MB free. Restarting the console "
                                "might free enough."), ws.run.player.notice
    ws.spine.exit_to_caller()
    monkeypatch.undo()
    open_cart(ws, "Hello Wasm")
    assert ws.run.player.cart_error is None and ws.run.player.notice is None


def test_a_heap_cut_too_fine_for_pages_opens_the_notice_before_the_load(tmp_path,
                                                                       monkeypatch):
    """On a board whose big blocks are PSRAM pages (#363), the Player's fit
    check counts the free a load can use as the kernel's VM-stop verdict
    does (moy_wasm_usable_free): a heap whose pieces hold too few whole
    pages opens the notice before anything loads, where the plain free
    total would have passed it and the load then failed for want of pieces.
    With the pages there, the same cart goes on to its load."""
    _binding_or_skip()
    from runtime import moy_wasm
    mb = 1024 * 1024
    ws = host_app.build_workstation(_store(tmp_path, _huge))
    monkeypatch.setattr(moy_wasm, "MEMORY_LIMIT", 128 * mb)
    monkeypatch.setattr(moy_wasm, "PAGES_FROM", 256 * 1024)
    loads = []

    class Loads(_Runtime):
        def __call__(self, ns, src):
            loads.append(src)
            raise RuntimeError("refused: the load was reached")

    rt = ws.runtimes["wasm"] = Loads(ws.runtimes["wasm"])
    monkeypatch.setattr(moy_wasm, "PAGES_ROOM", 8 * mb)      # 128 MB free, 8 MB of it pages
    cart = next(c for c in ws.carts.all if c["title"] == "Huge Wasm")
    assert rt.fit(cart)[0] < rt.memory()[0], "the plain free total would pass it"
    open_cart(ws, "Huge Wasm")
    p = ws.run.player
    assert p.notice == ("Huge Wasm needs 82.7 MB of memory to run. This console has "
                        "50.3 MB free. Restarting the console might free "
                        "enough."), p.notice
    assert p.notice_title == "Too big for this console." and loads == []
    ws.spine.exit_to_caller()
    monkeypatch.setattr(moy_wasm, "PAGES_ROOM", 128 * mb)    # the same free, all pages
    open_cart(ws, "Huge Wasm")
    assert ws.run.player.notice is None and len(loads) == 1
    assert ws.run.player.cart_error.endswith("refused: the load was reached")


class _Runtime:
    """The host runtime with its reports kept and its start replaced."""

    def __init__(self, real, start=None, memory=None):
        self.real = real
        self.start = start
        self.mem = memory

    def fit(self, cart):
        f = self.real.fit(cart)
        if f is None or self.mem is None:
            return f
        return f[0], f[1], self.mem[0], self.mem[1]

    def memory(self):
        return self.mem if self.mem is not None else self.real.memory()

    def __call__(self, ns, src):
        if self.start is not None:
            raise self.start
        return self.real(ns, src)


def test_a_load_that_still_runs_out_of_memory_gets_the_same_notice(tmp_path):
    """The fit check passed, and the load failed for memory anyway -- the
    engines' "out of memory" text, or a MemoryError -- which is the same
    notice, saying the free total was there and not in usable pieces."""
    _binding_or_skip()
    ws = host_app.build_workstation(_store(tmp_path, _hello))
    real = ws.runtimes["wasm"]
    want = ("Hello Wasm needs 0.6 MB of memory to run. This console has 32.0 MB "
            "free, but not in pieces it can use. Restarting the console might free "
            "enough.")
    for exc in (RuntimeError("out of memory: AOT module instantiate failed: "
                             "allocate linear memory failed"),
                MemoryError("no PSRAM for the module file")):
        ws.runtimes["wasm"] = _Runtime(real, start=exc)
        open_cart(ws, "Hello Wasm")
        assert ws.run.player.notice == want, ws.run.player.notice
        ws.spine.exit_to_caller()
    # any other start failure stays an error, with its own words
    ws.runtimes["wasm"] = _Runtime(real, start=RuntimeError("refused: bad signature"))
    open_cart(ws, "Hello Wasm")
    assert ws.run.player.notice is None
    assert ws.run.player.cart_error.endswith("refused: bad signature")


def test_a_compiled_run_reserves_its_footprint_meets_it_and_gives_it_back(tmp_path,
                                                                        monkeypatch):
    """The load's footprint is the run's reservation (native/moy_kernel/moy_mem.h,
    THE RUNS): asked before the load, met once the load is answered, and
    gone at the run's end; a refused fit or a failed load leaves none."""
    _binding_or_skip()
    import moy_mem
    ws = host_app.build_workstation(_store(tmp_path, _hello))
    real = ws.runtimes["wasm"]
    asked = []
    need = moy_mem.need

    def watched(total, block):
        asked.append((total, block, moy_mem.heap_lent()))
        return need(total, block)
    monkeypatch.setattr(moy_mem, "need", watched)
    open_cart(ws, "Hello Wasm")
    assert ws.run.player.notice is None and ws.run.player.cart_error is None
    total, block = real.fit(ws.cart)[:2]
    assert asked == [(total, block, False), (0, 0, True)], "reserved, then met"
    assert moy_mem.stats()[17:19] == (0, 1), "nothing left to take, the row reserving"
    ws.spine.exit_to_caller()
    assert not moy_mem.heap_lent(), "the run's end gives it back"
    for runtime in (_Runtime(real, memory=(1, 1)),
                    _Runtime(real, start=RuntimeError("refused: bad signature"))):
        ws.runtimes["wasm"] = runtime
        open_cart(ws, "Hello Wasm")
        assert ws.run.player.notice or ws.run.player.cart_error
        assert not moy_mem.heap_lent()
        ws.spine.exit_to_caller()


@pytest.fixture
def stops(monkeypatch):
    """A console whose board has the VM stop: `room(free, held[, media,
    beside])` is what its verdict reads for Hello Wasm, `stops.vm` how often it stopped."""
    from runtime import moy_play as mp
    try:
        mp._play()
    except RuntimeError as exc:
        pytest.skip(str(exc))
    got = types.SimpleNamespace(vm=0, need=(600000, 40000))

    def stop():
        got.vm += 1

    def room(free, held, media=0, beside=0):
        monkeypatch.setitem(sys.modules, "moy_kernel",
                            types.SimpleNamespace(stop=stop, resume=lambda rec: None))
        mp.stop_room(got.need + (free, free, held), media, beside)
    got.room = room
    yield got
    mp.stop_room(None)


def _short_check(ws, monkeypatch):
    ws.runtimes["wasm"].mem = (500000, 500000)      # the Player's own fit check


def _short_load(ws, monkeypatch):
    ws.runtimes["wasm"].start = RuntimeError("out of memory: allocate linear memory failed")


def _short_world(ws, monkeypatch):
    def none(*a):
        raise MemoryError("memory allocation failed, allocating 4096 bytes")
    monkeypatch.setattr(ws.run.player, "_prepare_world", none)


@pytest.mark.parametrize("short", (_short_check, _short_load, _short_world))
def test_a_game_whose_room_goes_after_the_verdict_plays_by_the_stopped_path(
        tmp_path, monkeypatch, stops, short):
    """The kernel's verdict keeps the VM for a game that fits, and the room is
    gone by the load (Doom beside Music and Moy Mesh on a T-Deck, refused in
    one launch of two): the VM stops and the game plays, no notice, nothing
    left reserved."""
    _binding_or_skip()
    import moy_mem
    from runtime import moy_play as mp
    ws = host_app.build_workstation(_store(tmp_path, _hello))
    ws.runtimes["wasm"] = _Runtime(ws.runtimes["wasm"])
    short(ws, monkeypatch)
    stops.room(800000, 1 << 20)
    open_cart(ws, "Hello Wasm")
    pl = ws.run.player
    assert (stops.vm, pl.notice, pl.cart_error) == (1, None, None)
    assert mp.info()[11] == "stops" and mp.info()[6] is False, "the run the stop carries"
    assert not moy_mem.heap_lent()
    mp.end(mp.current())


def test_the_verdict_counts_what_the_run_takes_ahead_of_its_load(tmp_path, stops):
    """The audio session and the frame's scratch come out of the same room: a
    game that fits only without them is one the VM stops for, and one that
    fits with them reserves them too."""
    _binding_or_skip()
    import moy_mem
    from runtime import moy_play as mp
    ws = host_app.build_workstation(_store(tmp_path, _hello))
    stops.room(800000, 1 << 20, beside=213000)
    open_cart(ws, "Hello Wasm")
    assert stops.vm == 1 and mp.info()[11] == "stops" and not moy_mem.heap_lent()
    mp.end(mp.current())
    held = []
    prepare = ws.run.player._prepare_world
    ws.run.player._prepare_world = lambda *a: held.append(moy_mem.stats()[17]) or prepare(*a)
    ws.run.player._stopping = False
    stops.room(900000, 1 << 20, beside=213000)
    open_cart(ws, "Hello Wasm")
    assert stops.vm == 1 and held == [813000] and ws.run.player.cart_error is None


def test_the_kernels_frame_bytes_are_the_canvas_s_scratch():
    """MOY_PLAY_FRAME_BYTES, the verdict's, against frame_scratch, which asks
    for it: a cart whose frames are all indices takes half a frame less."""
    import re

    import device_canvas
    import moycore_glue
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    text = open(os.path.join(root, "native", "moy_play", "moy_play.h")).read()
    rest = re.search(r"\(uint32_t\)\(bpp\) \* \(uint32_t\)\(w\) \* \(uint32_t\)\(h\) \+ (.*)\)", text)
    tail = sum(int(n) for n in re.findall(r"(\d+)u", rest.group(1)))
    for bpp in (1, 2):
        asked = []
        cf = types.SimpleNamespace(scratch=asked.append, bpp=bpp,
                                   PATCH_BYTES=moycore_glue.CartFrame.PATCH_BYTES)
        device_canvas.DeviceCanvas.frame_scratch(None, cf, 320, 240)
        assert asked == [bpp * 320 * 240 + tail]


def test_a_module_says_whether_it_can_leave_a_direct_colour_frame(tmp_path):
    from runtime import moy_play as mp
    try:
        mp._lib()
    except RuntimeError as exc:
        pytest.skip(str(exc))
    for name, want in (("blit", False), ("blit565", True)):
        d = tmp_path / name
        d.mkdir()
        (d / "main.wasm").write_bytes(wat.assemble(
            '(module (import "moy" "%s" (func (param i32))) (memory (export "memory") 1))' % name))
        assert mp.direct(str(d / "main.wasm")) is want
        assert mp.direct(str(d / "main.wasm")) is want, "from the last head read"
    assert mp.direct(str(tmp_path / "none.wasm")) is True


def _shrinking(real, room):
    """The console's runtime, whose load finds PSRAM as `room()` leaves it."""
    def load(ns, src):
        room()
        raise MemoryError("no PSRAM for the module file")
    load.fit = real.fit
    return load


def test_a_game_that_does_not_fit_with_the_vm_down_either_is_refused(tmp_path, stops):
    """The notice is for a game no path has room for; nothing stays reserved."""
    _binding_or_skip()
    import moy_mem
    ws = host_app.build_workstation(_store(tmp_path, _hello))
    ws.runtimes["wasm"] = _shrinking(ws.runtimes["wasm"], lambda: stops.room(500000, 50000))
    stops.room(700000, 50000)
    open_cart(ws, "Hello Wasm")
    assert stops.vm == 0 and not moy_mem.heap_lent()
    assert ws.run.player.notice.startswith("Hello Wasm needs ")


def test_the_music_is_asked_about_when_only_its_room_would_do(tmp_path, monkeypatch, stops):
    _binding_or_skip()
    import moy_mem
    ws = host_app.build_workstation(_store(tmp_path, _hello))
    ws.runtimes["wasm"] = _shrinking(ws.runtimes["wasm"],
                                     lambda: stops.room(500000, 0, 1 << 20))
    asked = []
    monkeypatch.setattr(ws.notices, "ask_stop_music", lambda cart: asked.append(cart["title"]))
    stops.room(700000, 0, 1 << 20)
    open_cart(ws, "Hello Wasm")
    assert asked == ["Hello Wasm"] and stops.vm == 0
    assert ws.run.player.notice is None and not moy_mem.heap_lent()


def test_the_verdict_reserves_what_it_read_until_the_run_ends(tmp_path, monkeypatch, stops):
    """From the verdict to the load the game's footprint is reserved, so
    nothing the console makes meanwhile grows into it; a start that raises on
    the way gives it back."""
    _binding_or_skip()
    import moy_mem
    ws = host_app.build_workstation(_store(tmp_path, _hello))
    pl = ws.run.player
    seen = []
    prepare = pl._prepare_world

    def watched(*a):
        seen.append(moy_mem.stats()[17])
        if len(seen) > 1:
            raise ValueError("a start that fails")
        return prepare(*a)
    monkeypatch.setattr(pl, "_prepare_world", watched)
    stops.room(800000, 1 << 20)
    open_cart(ws, "Hello Wasm")
    assert seen == [stops.need[0]] and pl.cart_error is None and stops.vm == 0
    ws.spine.exit_to_caller()
    assert not moy_mem.heap_lent()
    try:
        open_cart(ws, "Hello Wasm")
    except ValueError:
        pass
    assert len(seen) == 2 and not moy_mem.heap_lent()


def test_a_console_whose_largest_block_is_too_small_says_so(tmp_path):
    _binding_or_skip()
    ws = host_app.build_workstation(_store(tmp_path, _hello))
    ws.runtimes["wasm"] = _Runtime(ws.runtimes["wasm"],
                                   memory=(32 * 1024 * 1024, 100 * 1024))
    open_cart(ws, "Hello Wasm")
    assert ws.run.player.notice == ("Hello Wasm needs 0.3 MB of memory in one "
                                "piece. The biggest piece this console has free "
                                "is 0.0 MB. Restarting the console might free "
                                "enough."), ws.run.player.notice


def _parked_desk(tmp_path):
    """A P4-shaped console in console mode over three parked windows."""
    ws = host_app.build_workstation(_store(tmp_path, _hello), sys_size=(1024, 600),
                                    font_scale=1, windowed=True)
    for app in ("settings", "handbook", "files"):
        if app == "settings":
            ws.open_settings()
        else:
            ws.spine.open_app(ws.app(app))
    ws.wm.sync_windows()
    wins = dict(ws.wm.windows)
    ws.home.open_library()                            # the desk's PLAY
    ws.launcher_layer.prealloc_retained()
    return ws, wins



class _Ledger(_Runtime):
    """The host runtime whose memory is the ledger's fake PSRAM (free,
    largest), and whose need may be set."""

    def __init__(self, real, need=None):
        super().__init__(real)
        self.need = need

    def fit(self, cart):
        from runtime import moy_mem as mm
        need = self.need if self.need is not None else self.real.fit(cart)
        st = mm.stats()
        return need[0], need[1], st[0], st[1]


@pytest.fixture
def fake_psram():
    """The ledger over a fake PSRAM heap, so a fit's need meets the caches the
    desk holds (native/moy_kernel/moy_mem.h, THE RUNS); the host's own again
    afterwards."""
    from runtime import moy_mem as mm
    mm.fake(24 << 20, 1 << 16)
    yield mm
    mm.need_end()
    mm.fake(0)


STAMP = 1024 * 600 // 3 + 1                # under one parked window's stamp


def test_a_fit_that_needs_room_gets_it_through_the_needs_drops(tmp_path, fake_psram):
    """A compiled cart whose load finds PSRAM short reserves its footprint
    once the ledger's drops make the room: the parked windows' stamps first,
    oldest first, no further than the need (native/moy_kernel/memory_budget.md,
    decision 6); a dropped stamp's window draws again when the desk comes
    back."""
    _binding_or_skip()
    mm = fake_psram
    ws, wins = _parked_desk(tmp_path)
    rt = ws.runtimes["wasm"] = _Ledger(ws.runtimes["wasm"])
    cart = next(c for c in ws.carts.all if c["title"] == "Hello Wasm")
    total = rt.fit(cart)[0]
    filler = mm.take(mm.kind_row(mm.KERNEL), mm.stats()[0] - total + STAMP + STAMP // 2)
    assert filler
    drops = mm.stats()[10]
    open_cart(ws, "Hello Wasm")
    assert ws.run.player.notice is None and ws.run.player.cart_error is None
    assert mm.stats()[10] == drops + 2
    assert [k for k, w in wins.items() if not w.buf.live] == ["settings", "handbook"]
    ws.spine.exit_to_caller()
    mm.give(filler)
    ws.home.open_desk()
    ws.wm.sync_windows()
    assert all(w.buf.live for w in ws.wm.windows.values())


def test_a_fit_that_never_passes_says_so_once_and_drops_nothing(tmp_path, fake_psram):
    """A need the caches cannot make is refused at once: the fit notice, one
    refusal counted, and no cache dropped for nothing."""
    _binding_or_skip()
    mm = fake_psram
    ws, wins = _parked_desk(tmp_path)
    st = mm.stats()
    ws.runtimes["wasm"] = _Ledger(ws.runtimes["wasm"], need=(st[0] + st[15] + (1 << 20), 0))
    refused, drops = st[7], st[10]
    open_cart(ws, "Hello Wasm")
    assert ws.run.player.notice is not None
    assert ws.run.player.notice_title == "Too big for this console."
    assert mm.stats()[7] == refused + 1 and mm.stats()[10] == drops
    assert all(w.buf.live for w in wins.values())
    assert not mm.heap_lent()


def test_a_fit_short_after_the_reservation_reads_again_with_the_room_made(tmp_path, fake_psram):
    """The reservation drops caches for free bytes and a block; a board's
    usable room counts whole pages, so a fit still short after it reads again
    through the runtime's `fit_room` (moy_wasm.fit's `room`: the caches
    dropped one at a time until the load fits), and the cart runs where that
    one fits (#389)."""
    _binding_or_skip()
    mm = fake_psram
    ws, _wins = _parked_desk(tmp_path)
    led = _Ledger(ws.runtimes["wasm"])
    asked = []

    class Paged(type(led)):
        def fit(self, cart):
            got = super().fit(cart)
            return got[0], got[1], got[0] - 1, got[3]      # the pages fall short

        def fit_room(self, cart):
            asked.append(cart["title"])
            return super().fit(cart)
    ws.runtimes["wasm"] = Paged(led.real)
    open_cart(ws, "Hello Wasm")
    assert asked == ["Hello Wasm"]
    assert ws.run.player.notice is None and ws.run.player.cart_error is None
    ws.spine.exit_to_caller()


def test_the_hosts_fit_sizes_main_wasm_by_the_interpreted_rule(tmp_path):
    """The host's moy_wasm.fit, a board's in shape: main.wasm (the host has no
    compiled-module tier) sized by the interpreted rule against the host's
    limit, its pages capped at 1 GiB, and None with nothing to size."""
    _binding_or_skip()
    from runtime import moy_wasm
    wasm_cart.build(HELLO, str(tmp_path / "hello.moy"))
    folder = str(tmp_path / "hello.moy")
    size = os.path.getsize(os.path.join(folder, "main.wasm"))
    need = moy_wasm.interp_footprint(3 * 65536, size)
    have = moy_wasm.usable(3 * 65536, size, True)
    assert moy_wasm.fit(folder, "main.wasm", 3) == need + have
    capped = moy_wasm.fit(folder, "main.wasm", 65536)
    assert capped[:2] == moy_wasm.interp_footprint(16384 * 65536, size)
    assert moy_wasm.fit(folder, "gone.wasm", 3) is None
    assert moy_wasm.fit(folder, "main.wasm", 0) is None


def test_the_notice_never_reads_as_a_fit():
    """What a cart needs rounds up and what the console has rounds down, so
    a refusal can never print the same two numbers."""
    from runtime.player import fit_notice
    mb = 1024 * 1024
    text = fit_notice("Doom", (int(2.95 * mb), mb), (int(2.94 * mb), 2 * mb))
    assert text == ("Doom needs 3.0 MB of memory to run. This console has 2.9 MB "
                    "free. Restarting the console might free enough.")
    assert fit_notice("Doom", None, None) == (
        "Doom needs more memory than this console has free. Restarting the console "
        "might free enough.")


# -- a cart built for a newer console ----------------------------------------------

NEWER = os.path.join(FIXTURES, "newer.moy")
NEWER_NOTICE = "It uses later. Update in Settings, then try again."


def _newer(root):
    wasm_cart.build(NEWER, os.path.join(root, "newer.moy"))


def test_a_cart_built_for_a_newer_console_opens_the_notice_not_an_error(tmp_path):
    """Newer Wasm imports `later`, which no console's table has: refused
    before it loads -- nothing reaches the engine, so there is no load error
    and no trap when the cart would call it -- on the Player's panel drawn
    as a notice naming what is missing, and the console runs the next cart
    as before."""
    _binding_or_skip()
    from runtime import player
    from runtime.dev_channel import _remote_state
    ws = host_app.build_workstation(_store(tmp_path, _newer, _hello))
    open_cart(ws, "Newer Wasm")
    p = ws.run.player
    assert p.notice == NEWER_NOTICE, p.cart_error
    assert p.notice_title == "Needs a newer console."
    assert p.lua is None and p.update is None and p.draw is None
    assert not ws.wm.top_is("menu"), "a notice threw into the Editor"
    _frames(ws, 3)
    st = _remote_state(ws)
    assert st["notice"] == p.notice and st["cart_error"] is None
    ws.spine.exit_to_caller()
    open_cart(ws, "Hello Wasm")
    assert ws.run.player.cart_error is None and ws.run.player.notice is None


OLDER = os.path.join(FIXTURES, "older.moy")


def _older(root):
    wasm_cart.build(OLDER, os.path.join(root, "older.moy"))


def test_a_cart_built_against_an_older_type_opens_the_update_notice(tmp_path):
    """Older Wasm imports `touch` at level 1's type, touch(out), where the
    console registers touch(i, out): refused before it loads -- no load
    error, no interpreter retry -- under "Needs an update.", with the import
    in the stop card's details, and the console runs the next cart as
    before."""
    _binding_or_skip()
    ws = host_app.build_workstation(_store(tmp_path, _older, _hello))
    open_cart(ws, "Older Wasm")
    p = ws.run.player
    assert p.notice_title == "Needs an update.", p.cart_error
    assert p.notice == "It was made for an older console. Get it again from Get Carts."
    assert p.notice_detail == "imports touch at an older type"
    assert p.lua is None and not p.newer
    ws.spine.exit_to_caller()
    open_cart(ws, "Hello Wasm")
    assert ws.run.player.cart_error is None and ws.run.player.notice is None



SFX_LEVEL2 = os.path.join(FIXTURES, "sfx_level2.moy")


def test_a_level_2_cart_importing_sfx_loads_and_plays_its_sound(tmp_path):
    """Level 2 Sfx imports sfx(n, chan) as every compiled cart built before
    sfx_part did: the console still registers that type (moy-spec SPEC.md
    16.3), so it loads with no notice and its sound reaches the session
    whole, offset and length 0."""
    _binding_or_skip()
    from runtime import audio_binding
    a = audio_binding.get()
    if a is None:
        pytest.skip("no host audio library")
    ws = host_app.build_workstation(_store(
        tmp_path, lambda root: wasm_cart.build(SFX_LEVEL2, os.path.join(root, "sfx_level2.moy"))))
    a.trace(True)
    open_cart(ws, "Level 2 Sfx")
    p = ws.run.player
    _frames(ws, 3)
    played = [tuple(r[2:]) for r in a.trace() if r[1] == 4]         # moy_aud.h's MOY_AUD_T_SFX
    a.trace(False)
    assert p.notice is None and p.cart_error is None, (p.notice, p.cart_error)
    assert played == [(0, -1, 0, 0)], played

def test_a_cart_the_table_refuses_never_reaches_the_kernels_launch(tmp_path, monkeypatch):
    """The imports are held to the table before the kernel's launch, whose
    verdict may stop the VM (native/moy_play/moy_play_stop.c): Older Wasm
    opens its update notice with no run launched, so a board never stops its
    VM for a cart the console refuses."""
    _binding_or_skip()
    ws = host_app.build_workstation(_store(tmp_path, _older, _hello))
    launched = []
    pace = ws.run.player.pace
    real = pace.launch
    monkeypatch.setattr(pace, "launch", lambda cart, *tier: launched.append(cart) or real(cart, *tier))
    open_cart(ws, "Older Wasm")
    assert ws.run.player.notice_title == "Needs an update.", ws.run.player.cart_error
    assert launched == []
    ws.spine.exit_to_caller()
    open_cart(ws, "Hello Wasm")
    assert [c["title"] for c in launched] == ["Hello Wasm"]


def test_a_stopped_run_that_failed_opens_on_its_panel_when_the_vm_is_back(tmp_path):
    """A run the kernel stopped the VM for that was refused or raised ends
    with its words on it (moy_play_fail) and never holds the VM down: the
    return start (console_home.resume_launcher, over the record the stop
    wrote) opens its cart on the Player's panel with those words and loads
    nothing -- a raise's under its own title, the kernel's fit refusal under
    the fit notice, an import at an older type under the update notice, as
    each reads with the VM up -- and the cart plays at its next start. A run
    that ended any other way leaves the launcher."""
    _binding_or_skip()
    from runtime import moy_play as mp
    from runtime.dev_channel import _remote_state
    ws = host_app.build_workstation(_store(tmp_path, _hello))
    path = _cart(ws, "Hello Wasm")["path"]
    p = ws.run.player

    def back(say, text, why=mp.END_CRASH):
        rec = ws.home.resume_record(path)
        run = mp.launch(path, False)
        mp.set_down(run)
        if text is not None:
            assert mp.fail(run, say, text) == 0
        mp.end(run, why)
        ws.home.resume_launcher(rec)
        return _remote_state(ws)

    trap = "native stack overflow [stack 0x3fc8a000+812 bound +2048]"
    st = back(-1, trap)
    assert st["cart"] == "Hello Wasm" and st["cart_error"] == trap, st
    assert p.notice is None and p.lua is None
    ws.spine.exit_to_caller()

    fit = "Hello Wasm needs 2.8 MB of memory to run. This console has 0.7 MB free."
    back(2, fit)                                # MOY_SAY_FIT
    assert p.notice == fit and p.notice_title == "Too big for this console.", p.notice_title
    ws.spine.exit_to_caller()

    back(-1, "imports moy.touch, which is not in the import table at that type")
    assert p.notice_title == "Needs an update." and "moy.touch" in p.notice_detail
    ws.spine.exit_to_caller()

    open_cart(ws, "Hello Wasm")
    assert p.cart_error is None and p.notice is None and p.lua is not None
    ws.spine.exit_to_caller()

    st = back(-1, None, mp.END_MENU)
    assert st["cart"] is None, st


def test_a_load_refused_for_an_import_type_opens_the_update_notice(tmp_path, monkeypatch):
    """The engine's own refusal of an import at another type -- one the
    comparison did not read, an extension's -- opens the same notice, never
    the error panel, and keeps the engine's words as the detail."""
    _binding_or_skip()
    import moycore_glue
    err = "imports moybyte.ui_row, which is not in its extension's table at that type"

    def refused(self, ws, ns, src):
        raise RuntimeError(err)
    monkeypatch.setattr(moycore_glue.WasmRun, "__init__", refused)
    ws = host_app.build_workstation(_store(tmp_path, _hello))
    open_cart(ws, "Hello Wasm")
    p = ws.run.player
    assert p.notice_title == "Needs an update.", p.cart_error
    assert err in p.notice_detail


def test_a_console_without_write_erase_and_list_files_refuses_a_cart_that_keeps_files(
        tmp_path, monkeypatch):
    """A console whose table predates write, erase and list_files (moy-spec SPEC.md
    16.12) refuses Files Wasm, which imports all three, naming them in the
    order the module imports them; the console that has them plays it."""
    _binding_or_skip()
    from runtime import wasm_binding
    table = wasm_binding.table()
    assert {"cls", "read", "write", "erase", "list_files", "list"} <= set(table)
    older = {n: t for n, t in table.items() if n not in ("write", "erase", "list_files")}
    real = wasm_binding.missing
    monkeypatch.setattr(wasm_binding, "missing", lambda head, table=None: real(head, older))
    ws = host_app.build_workstation(_store(tmp_path, _files))
    open_cart(ws, "Files Wasm")
    assert ws.run.player.notice == ("It uses write, erase, list_files. Update in Settings, "
                                "then try again."), \
        ws.run.player.cart_error
    ws.spine.exit_to_caller()
    monkeypatch.undo()
    open_cart(ws, "Files Wasm")
    assert ws.run.player.notice is None and ws.run.player.cart_error is None


def test_the_board_and_browser_runtime_holds_imports_to_its_engines_table(
        tmp_path, monkeypatch):
    """device/moycore_glue.WasmRuntime -- the boards' and the browser
    console's -- asks its engine's C (moycore.wasm_missing) with the cart's
    folder and module, and answers what it says; an engine that reports
    nothing leaves the load to answer, and so does a cart with no folder."""
    from device import moycore_glue
    asked = []

    def wasm_missing(folder, main):
        asked.append((folder, main))
        return ["later"], []
    monkeypatch.setattr(moycore_glue, "_moycore",
                        types.SimpleNamespace(wasm_missing=wasm_missing))
    rt = moycore_glue.WasmRuntime(None)
    cart = {"path": str(tmp_path / "newer.moy")}
    assert rt.missing(cart) == (["later"], [])
    assert rt.missing(dict(cart, main="game.wasm")) == (["later"], [])
    assert asked == [(cart["path"], "main.wasm"), (cart["path"], "game.wasm")]
    assert rt.missing({"main": "main.wasm"}) is None
    monkeypatch.setattr(moycore_glue, "_moycore", types.SimpleNamespace())
    assert rt.missing(cart) is None


def test_the_engines_c_reads_the_module_in_its_folder_against_its_table(tmp_path):
    """moycore.wasm_missing reads main.wasm's head from the cart's folder in
    C and holds it to the table its engine registers: Newer Wasm imports
    `later`, which no console's table has; a module that is not there, or
    imports nothing missing, answers None."""
    _binding_or_skip()
    wasm_cart.build(NEWER, str(tmp_path / "newer.moy"))
    wasm_cart.build(HELLO, str(tmp_path / "hello.moy"))
    assert moycore.wasm_missing(str(tmp_path / "newer.moy"), "main.wasm") == (["later"], [])
    assert moycore.wasm_missing(str(tmp_path / "newer.moy"), "gone.wasm") is None
    assert moycore.wasm_missing(str(tmp_path / "hello.moy"), "main.wasm") is None


def test_the_player_refuses_through_the_board_runtime_before_any_engine(
        tmp_path, monkeypatch):
    """The boards' load path end to end on the host: the Player asks the
    device glue's runtime, which refuses Newer Wasm before a WasmRun exists
    -- this host has no moycore, so a run would have raised instead."""
    from device import moycore_glue
    ws = host_app.build_workstation(_store(tmp_path, _newer))
    monkeypatch.setattr(moycore_glue, "_moycore", types.SimpleNamespace(
        WASM=1, wasm_missing=lambda folder, main: (["later"], [])))
    ws.runtimes["wasm"] = moycore_glue.WasmRuntime(ws)
    open_cart(ws, "Newer Wasm")
    assert ws.run.player.notice == NEWER_NOTICE, ws.run.player.cart_error


def test_missing_imports_reads_only_the_functions_moy_is_asked_for():
    """The one comparison (native/moycore/moycore_imports.h, through the
    host's library): names from module "moy" imported as functions, in
    the module's order, each once; another module's import or a memory is the
    load check's to refuse, not a missing name; bytes that are not a module,
    or a head cut short, answer what was read before them."""
    _binding_or_skip()
    from runtime.wasm_binding import missing as missing_imports
    blob = wat.assemble("""(module
      (import "env" "sleep" (func (param i32)))
      (import "moy" "cls" (func (param i32)))
      (import "moy" "later" (func))
      (import "moy" "mem" (memory 1 1))
      (import "moy" "flag" (global i32))
      (import "moy" "later" (func (param i32)))
      (import "moy" "sooner" (func))
      (memory (export "memory") 1 1))""")
    table = {"cls": "(i)", "sleep": "(i)", "mem": None, "flag": None}
    assert missing_imports(blob, table) == (["later", "sooner"], [])
    assert missing_imports(blob, dict(table, later=None, sooner="()")) == ([], [])
    assert missing_imports(b"not a module", table) == ([], [])
    cut = blob.index(b"sooner")
    assert missing_imports(blob[:cut], table) == (["later"], [])


def test_missing_imports_holds_each_name_to_the_tables_type():
    """A name the table has at another type is retyped, not absent: a
    pointer, a length or a string in the row (`*`, `~`, `$`) is one i32 in
    the module, and a row with no signature takes any type."""
    _binding_or_skip()
    from runtime.wasm_binding import missing as missing_imports
    blob = wat.assemble("""(module
      (import "moy" "touch" (func (param i32) (result i32)))
      (import "moy" "print" (func (param i32 i32 i32 i32)))
      (import "moy" "rnd" (func (param f32) (result f32)))
      (import "moy" "raw" (func (param i64)))
      (import "moy" "touch" (func (param i32) (result i32)))
      (memory (export "memory") 1 1))""")
    table = {"touch": "(i*)i", "print": "($~ii)", "rnd": "(f)f", "raw": None}
    assert missing_imports(blob, table) == ([], ["touch"])
    assert missing_imports(blob, dict(table, touch="(*)i")) == ([], [])
    assert missing_imports(blob, dict(table, touch="(*)i", rnd="(i)f")) == ([], ["rnd"])


# -- the compiled module's name on a board ---------------------------------------


def test_the_tool_and_the_board_name_the_compiled_module_alike(tmp_path):
    """The module a console looks for (moy_play.module, the C every tier
    runs) is the file tools/wasm_cart.py names for its chip and format; one
    of another format is not this console's, and main.wasm plays on the
    interpreter; with no chip (the browser's engine) no module is looked for."""
    import moy_play
    from tools import wasm_module
    fmt = wasm_module.format_version()
    for main in ("main.wasm", "doom.wasm", "game"):
        for chip in ("esp32s3", "esp32p4"):
            d = tmp_path / ("%s-%s" % (main, chip))
            d.mkdir()
            (d / main).write_bytes(b"\0asm\1\0\0\0")
            for other in ("0", "2", "99"):
                if other != fmt:
                    (d / wasm_cart.aot_name(main, chip, other)).write_bytes(b"old")
            assert moy_play.module(str(d), main, chip, fmt) == (str(d / main), True, 8)
            (d / wasm_cart.aot_name(main, chip)).write_bytes(b"aot")
            assert moy_play.module(str(d), main, chip, fmt) == (
                str(d / wasm_cart.aot_name(main, chip)), False, 3)
            assert moy_play.module(str(d), main, None, None) == (str(d / main), True, 8)
    assert moy_play.module(str(tmp_path), "main.wasm", "esp32s3", fmt) is None


def test_the_board_reads_the_head_up_to_the_memory_section(tmp_path):
    import moy_play
    out = wasm_cart.build(HELLO, str(tmp_path / "hello.moy"))
    blob = open(out["main"], "rb").read()
    head = moy_play.wasm_head(out["main"])
    assert blob.startswith(head) and 8 < len(head) < len(blob)
    sections = [sid for sid, _n, _b in __import__(
        "tools.wasm_module", fromlist=["sections"]).sections(blob)]
    assert 5 in sections


_SHAPE_SHIM = r"""
#include "moy_wasm_footprint.h"
void sfp(uint64_t m, uint64_t n, int shape, uint64_t from, uint64_t *t, uint64_t *b)
{ moy_wasm_shape_footprint(m, n, shape, from, t, b); }
void fp(uint64_t m, uint64_t n, uint64_t from, uint64_t *t, uint64_t *b)
{ moy_wasm_footprint(m, n, from, t, b); }
void ifp(uint64_t m, uint64_t n, uint64_t from, uint64_t *t, uint64_t *b)
{ moy_wasm_interp_footprint(m, n, from, t, b); }
uint64_t paged(uint64_t m, uint64_t n, int shape, uint64_t from)
{ return moy_wasm_paged(m, n, shape, from); }
"""


def test_an_xip_module_in_place_holds_neither_its_file_nor_its_text(tmp_path):
    """An XIP module's text runs where it lies (native/moy_store/code_area.md,
    section 5): in place, the load is the linear memory's own block, the pool,
    the data sections the loader maps and the stack; from its file, the file
    besides, kept for the run. The first two shapes are the AOT and the
    interpreter's own footprints."""
    import ctypes
    from runtime.host import native_build
    (tmp_path / "shape_shim.c").write_text(_SHAPE_SHIM)
    part = native_build.Part("shape", ["shape_shim.c", "moy_wasm_footprint.h"],
                             [str(tmp_path), os.path.join(ROOT, "native", "moy_wasm")])
    path = native_build.build_parts("shape", [part], str(tmp_path / "build"))
    if path is None:
        pytest.skip(native_build.explain_no_cc())
    U64, P64 = ctypes.c_uint64, ctypes.POINTER(ctypes.c_uint64)
    lib = native_build.load_cdll(path, (
        ("sfp", [U64, U64, ctypes.c_int, U64, P64, P64], None),
        ("fp", [U64, U64, U64, P64, P64], None),
        ("ifp", [U64, U64, U64, P64, P64], None),
        ("paged", [U64, U64, ctypes.c_int, U64], U64)))

    def call(fn, *args):
        t, b = ctypes.c_uint64(), ctypes.c_uint64()
        fn(*args, ctypes.byref(t), ctypes.byref(b))
        return t.value, b.value

    def heap(n):
        return n + n // 32 + 1024

    memory, module = 30 * 65536, 700033           # Doom's memory and its S3 XIP module
    pool, stack = 256 * 1024 + module // 4, 16 * 1024
    for pages_from in (0, 256 * 1024):
        assert call(lib.sfp, memory, module, 0, pages_from) == call(lib.fp, memory, module, pages_from)
        assert call(lib.sfp, memory, module, 1, pages_from) == call(lib.ifp, memory, module, pages_from)
        in_place = call(lib.sfp, memory, module, 3, pages_from)
        from_file = call(lib.sfp, memory, module, 2, pages_from)
        assert in_place[0] == heap(memory) + pool + module // 16 + stack
        assert from_file[0] == in_place[0] + module
        # what running in place gives back against relocating into PSRAM
        aot = call(lib.fp, memory, module, pages_from)[0]
        assert aot - in_place[0] == module - module // 16
    # with pages, in place needs no one piece the module's size
    assert call(lib.sfp, memory, module, 3, 0)[1] == heap(max(heap(memory), pool))
    assert call(lib.sfp, memory, module, 3, 256 * 1024)[1] == heap(module // 16)
    assert lib.paged(memory, module, 3, 256 * 1024) == pool + memory
    assert lib.paged(memory, module, 2, 256 * 1024) == pool + memory + module
    # The T-Deck's stopped launch of the published doom-v7 (its S3 module
    # built `xip 0`, 718665 bytes, 30 pages): relocated, the load asks one
    # piece the module's size (moy_play_stop.c's STOP load line); the same
    # module built `xip 1` and installed asks none, its text in the area.
    doom = 30 * 65536, 718665
    assert call(lib.sfp, *doom, 0, 256 * 1024) == (3205403, 742147)
    total, block = call(lib.sfp, *doom, 3, 256 * 1024)
    assert block == heap(doom[1] // 16) < 64 * 1024
    assert total == 3205403 - (doom[1] - doom[1] // 16)
