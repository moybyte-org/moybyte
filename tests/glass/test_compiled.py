# Map (grep -n a name to jump there):
#   -- WASI commands in the shell     wasi_commands_run
#   -- the shortfall posted off the VM's task  a_posted_shortfall_is_served_on_the_vms_task
#   -- native (ELF) commands in the shell  elf_commands_run, elf_umode_isolates, elf_vectors, elf_makes_code, elf_publishes_code, elf_frame_edge, elf_held_frames, moy_rows_convert, elf_runs_in_place(_s3)
#   -- an unsigned module's admission  wasm_unsigned_cart_follows_its_consent
#   -- a native module Moybyte signed  signed_native_runs_by_default
#   -- a cart too big for the board   wasm_too_big_cart_opens_the_notice
#   -- the timed lanes                timed_lanes_run
#   -- a cart that runs out of native stack  wasm_deep_recursion_traps_with_its_numbers
#   -- Doom, the published cart       doom_frames_match_the_host
#   -- the engine's guards, while the desk is still fresh  the tests start here
#   -- the Player path                the floors, the frames on the glass, the refusals
#   -- the console over a native game  the pause card on the panel's picture
#   -- the showcase, Jet Teapot       the half- and full-width floors
#   -- the shell's compiled commands  the WASI, ELF and U-mode tests
"""The compiled tier really running (native/moy_wasm, native/moy_elf): the
engine's own guards while the desk is fresh, then the Player path from the
launcher with WiFi off -- the state a cart plays in -- its floors, its frames
on the glass, its refusals and traps, the showcase and Doom, the shell's
WASI and native commands and a P4's U-mode."""

import json
import os
import re
import time

import pytest

import glass
from glass import needs, chaos, perf
from on_glass import (Background, cart_up, APP_ROLES, APP_SHORT, APP_TREE, JET_TITLE, RESCAN, ROOT, STUCK,
                      STUCK_BUDGET_MS, WASM_APPS, WASM_CARTS, WASM_STEP_20000,
                      _RUN_CRC, _UI_FAIL, _UI_FRAMES, _door, _push_folder,
                      _line_since, _runs_clean, _said_since, _sh, _stopped_panel, _wasm_chip,
                      a_vm_free_frame_makes_no_crossing, app_tree_host_page, published_cart,
                      asks_full_access, jet_push, key_named,
                      known_look, native_opt, perf_diag, push_fixture, remove_carts, rest_holders, snd_plays, wasm_app_push,
                      wasm_build, wasm_modules, wasm_run, wasm_signing_key, wasm_tamper)


def wasm_hello_runs_and_foreign_modules_are_refused(board, board_dir, paths):
    """The engine end to end: this build's key is the tool's, the hello module
    loads from the cart store and returns the core's cycle count on the run
    thread, and every module the key or the signature does not vouch for is
    refused before anything in it runs -- another chip's by its signature,
    which names the chip it was signed for."""
    from tools import wasm_module as wm
    wasm_signing_key()
    chip = _wasm_chip(board_dir)
    assert board.pyval("__import__('moy_wasm').KEY", strict=True) == wm.key_tail(chip)
    r = wasm_run(board, paths["hello"], "step", (20000,))
    assert r["ok"], r["error"]
    assert r["value"] == WASM_STEP_20000, r
    assert r["loops"] == 1 and r["mismatches"] == 0, r
    assert r["wasm"] == wasm_modules(chip)[1], r["wasm"]
    assert 0 < r["stack_used"] < r["stack"], r
    print("\nWASM hello step(20000): load %d us, instantiate %d us, call %d us, "
          "stack %d of %d (%s), pool peak %d"
          % (r["load_us"], r["inst_us"], r["call_us"], r["stack_used"], r["stack"],
             "PSRAM" if r["stack_psram"] else "internal", r["pool_peak"]))
    for name, why in (("nokey", "refused: no moybyte.key"),
                      ("badformat", "refused: key mismatch 'format 0"),
                      ("badflags", "refused: key mismatch 'opt 2'"),
                      ("otherchip", "refused: bad signature"),
                      ("unsigned", "refused: unsigned module"),
                      ("tampered", "refused: bad signature")):
        r = wasm_run(board, paths[name], "step", (20000,))
        assert not r["ok"] and r["loops"] == 0, (name, r)
        assert r["error"].startswith(why), (name, r["error"])


def wasm_consent_lets_only_a_missing_signature_through(board, paths):
    """The engine with the cart's consent given (`allow_unsigned`, what
    app_perms.admits_unsigned hands a load of a cart granted "full_access"): a
    module with no signature loads and runs, its provenance key still
    checked -- an unsigned module keyed for another runtime is refused by
    the key -- and a module whose signature is present but does not verify
    is refused exactly as without it. The consent lets a missing signature
    through, nothing else."""
    wasm_signing_key()
    r = wasm_run(board, paths["unsigned"], "step", (20000,), allow_unsigned=True)
    assert r["ok"], r["error"]
    assert r["value"] == WASM_STEP_20000, r
    for name, why in (("unsigned_badformat", "refused: key mismatch 'format 0"),
                      ("tampered", "refused: bad signature"),
                      ("otherchip", "refused: bad signature")):
        r = wasm_run(board, paths[name], "step", (20000,), allow_unsigned=True)
        assert not r["ok"] and r["loops"] == 0, (name, r)
        assert r["error"].startswith(why), (name, r["error"])


def wasm_misaligned_access_is_exact(board, paths):
    """The compilers emit an access whose alignment they cannot see at its own
    width, because the boards' cores take a misaligned load or store in
    hardware (native/moy_wasm/README.md, "Misaligned access"). The guard
    module sweeps misaligned loads and stores of every width across 72 KB of
    linear memory and counts the ones that read or wrote the wrong bytes."""
    r = wasm_run(board, paths["misaligned"], "check")
    assert r["ok"], r["error"]
    print("\nWASM misaligned sweep: %d wrong, call %d us" % (r["value"], r["call_us"]))
    assert r["value"] == 0, r


def wasm_saturating_conversions_are_exact(board, paths):
    """The compiler's float-to-int conversions give wasm's answer at every
    limit on this board's core -- on the ESP32-S3 the saturating ones to 32
    bits are TRUNC.S and a NaN check, which leans on what the core does past
    the int32 range, and every one to 64 bits calls a helper this firmware's
    runtime must resolve, or the module does not load (#229;
    native/moy_wasm/README.md, "Float-to-int conversions"). The guard module
    converts NaNs, the infinities and both ends of the range and counts the
    results that differ."""
    r = wasm_run(board, paths["conversions"], "check")
    assert r["ok"], r["error"]
    print("\nWASM float-to-int conversions: %d wrong" % r["value"])
    assert r["value"] == 0, r


# The internal-SRAM stack variant is attempted only when the heap's largest
# free block holds this many stacks: the variant takes a whole stack from the
# region WiFi, BLE and the display's DMA share, and a desk that has had its
# radios up this boot keeps a few KB there (about 7 KB on the T-Deck, measured
# 2026-09-25) -- not enough to try it without starving the board.
WASM_INTERNAL_STACK_ROOM = 2


def wasm_run_stack_placements(board, paths):
    """The run stack in PSRAM (the boards' setting, `moy_wasm.STACK`) and in
    internal SRAM: the same answer, what each costs the internal heap for the
    run, and how fast. The internal variant runs only when the internal heap
    has room for it (WASM_INTERNAL_STACK_ROOM stacks in one block); otherwise
    it is recorded as skipped with the free figures that decided it, the same
    on a fresh board and a warm one. Returns {psram: result or None}."""
    out = {}
    stack = board.pyval("__import__('moy_wasm').STACK[0]", strict=True)
    for psram in (True, False):
        if not psram:
            free, largest = board.pyval("__import__('moy_wasm').mem()[:2]",
                                        strict=True)
            if largest < WASM_INTERNAL_STACK_ROOM * stack:
                print("\nWASM stack internal: skipped -- internal free %d, "
                      "largest block %d, wants %d" % (
                          free, largest, WASM_INTERNAL_STACK_ROOM * stack))
                out[psram] = None
                continue
        r = wasm_run(board, paths["hello"], "step", (400000,), psram_stack=psram)
        assert r["ok"], r["error"]
        out[psram] = r
        print("\nWASM stack %s: step(400000) %d us, stack used %d, run cost "
              "internal %d" % ("PSRAM" if psram else "internal", r["call_us"],
                               r["stack_used"], r["sram_before"] - r["sram_min"]))
    if out[False] is not None:
        assert out[True]["value"] == out[False]["value"]
    return out


def wasm_runaway_runs_to_its_end(board, paths, n=400000000):
    """What terminate() can do (README.md, "Stopping a run"): it raises the
    exception in the instance, and AOT code reads it only when an import
    returns. The hello module's `spin` calls none, so it runs to its natural
    end and THEN reports the termination. This pins that answer; a fork that
    adds loop-edge checks changes it, and this is the test to update then."""
    ref = wasm_run(board, paths["hello"], "spin", (n,))
    assert ref["ok"], ref["error"]

    def _stop(b):
        b.drain(ref["call_us"] / 5e6)
        assert b.pyval("__import__('moy_wasm').terminate()", strict=True) is True

    r = wasm_run(board, paths["hello"], "spin", (n,), during=_stop)
    assert not r["ok"] and "terminated by user" in r["error"], r
    assert r["terminated"] is True
    # The stop lands a fifth of the way in, so a run cut there reads ~0.2 of
    # the reference and one that ran to its end ~1.0. The reference is ONE
    # run, and a busy desk slows one by a tenth and more (the Guition P4:
    # 841 ms against its usual 745, the terminated run 753), so the bound sits
    # between the two answers rather than at the reference's own noise.
    assert r["run_us"] >= 0.6 * ref["run_us"], (r["run_us"], ref["run_us"])
    return ref["call_us"], r["run_us"]


def wasm_lua_after_wasm_keeps_its_sram(board, paths):
    """Guard 3: a Lua cart run after a wasm run keeps the internal SRAM it had
    before one -- moycore's report says the same about PSRAM fallback as a
    control run just before the wasm run. A COMPARISON, never an absolute: a
    console whose radios have been up this boot already sits below the Lua
    floor (#158), so the control falls back by itself there and the question
    is only whether the wasm run changed the answer. Same on a fresh board and
    a warm one."""
    def lua_run():
        board.cmd("run sakura lua", wait_for="REMOTE run")
        assert cart_up(board).get("cart"), "the Lua cart did not start"
        board.leave_cart()
        return board.state()["sram"]

    control = lua_run()
    r = wasm_run(board, paths["hello"], "step", (20000,), loops=5)
    assert r["ok"], r["error"]
    after = lua_run()
    print("\nWASM Lua sram before the wasm run %r, after %r" % (control, after))
    assert after["psram_fallback"] == control["psram_fallback"], (control, after)
    return control, after


def _push_one_shot(board, board_dir, local, dest):
    """`_push_folder` for a fixture one check uses and no later one reads (a
    variant of the hello cart, the huge, newer and deep carts, the folder
    reader): when the test that pushed the previous ones is not the one
    pushing now, those are taken off the store first, so they never stack. A
    board whose store is the 2.7 MB tail of a 16 MB flash has no room for
    eleven of them beside the showcase."""
    import push_cart as pc
    test = os.environ.get("PYTEST_CURRENT_TEST", "").split(" ")[0]
    owner, dests = getattr(board, "_one_shots", (None, []))
    if owner != test and dests:
        pc.remove_folders(board, [d.rstrip("/").rsplit("/", 1)[-1] for d in dests])
        dests = []
    _push_folder(board, board_dir, local, dest)
    board._one_shots = (test, dests + [dest])


# -- WASI commands in the shell (native/moy_wasm/moy_wasi.h) ---------------------------


def _where(board):
    """The serial session's folder, its HOME and the store the shell names:
    what a compiled command's files are resolved against (its roots are the
    store's), for a failure to say."""
    return "session: %r, carts root %r" % (
        _sh(board, "pwd; echo $HOME")[1],
        board.pyval("str(ws.carts_root)", timeout=20))


def wasi_commands_run(board, board_dir):
    """WASI commands (native/moy_wasm/moy_wasi.h) through the serial face's
    shell: wasi-sdk's cat and Rust's wasm32-wasip1 hello, each built unchanged
    by its toolchain and carrying this chip's module, and the probe
    with none, on the interpreter. Args, env, a pipe in and out, files in
    the user's folder, the exit code and a trap; a long run the door steps,
    the console's frames going on meanwhile, ended by `sh ^C` with 130; the
    Rust hello last, skipped where this machine has no rustc for
    wasm32-wasip1."""
    import tempfile
    from tools import wasm_cart
    chip = _wasm_chip(board_dir)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    tmp = tempfile.mkdtemp(prefix="moy_wasi_")
    rust = wasm_cart.rust_wasip1()
    for name, chips in (("wasi_cat", (chip,)), ("wasi_probe", ()), ("wasi_hello", (chip,))):
        if name == "wasi_hello" and not rust:
            continue
        out = os.path.join(tmp, name + ".moy")
        wasm_build(ROOT / "tests" / "fixtures" / "wasm" / (name + ".moy"), out, chips=chips)
        _push_folder(board, board_dir, out, root + "/" + name + ".moy")
    board.pyval(RESCAN, timeout=60)

    def runs(line, want):
        got = _sh(board, line, timeout=60)
        assert got == want, "%s -> %r (%s)" % (line, got, _where(board))

    runs("cd; mkdir -p Documents; cd Documents; printf 'one\\ntwo\\n' > wasi.txt; wasi.cat/cat wasi.txt", (0, ["one", "two"]))
    runs("wasi.probe/probe args a b | wasi.cat/cat", (0, ["0=probe", "1=args", "2=a", "3=b"]))
    runs("wasi.cat/cat < wasi.txt | wasi.probe/probe stdin", (0, ["8 bytes 2 lines"]))
    runs("export WASI_ON=glass; wasi.probe/probe env WASI_ON", (0, ["glass"]))
    runs("wasi.probe/probe files",
         (0, ["size 14", "entry b.txt", "read two", "read three", "gone yes"]))
    runs("wasi.probe/probe clock", (0, ["since 2000 yes, slept yes"]))
    runs("wasi.probe/probe exit 3", (3, ["leaving with 3"]))
    st, out = _sh(board, "wasi.probe/probe trap", timeout=60)
    assert st == 134 and "unreachable" in " ".join(out), (st, out)
    # a long run is a job the door steps: the frame goes on while it sleeps
    # (its wait on the module's thread) and while it spins (an import a
    # loop), and the channel's Ctrl-C ends it with 130 (a raw 0x03 is the
    # serial ISR's KeyboardInterrupt while the console runs)
    for verb in ("sleep", "spin"):
        n0 = len(board.lines)
        board._write_line("sh wasi.probe/probe " + verb)
        time.sleep(1.5)
        f0 = board.state(keys=("upcall_totals",))["upcall_totals"][0]       # the console's frame upcalls
        time.sleep(1.0)
        assert board.state(keys=("upcall_totals",))["upcall_totals"][0] > f0, "the frame stopped under " + verb
        board._write_line("sh ^C")
        assert _said_since(board, n0, "SH end 130", 30), board.lines[n0:]
    runs("wasi.probe/probe exit 3", (3, ["leaving with 3"]))    # its record went
    runs("rm wasi.txt", (0, []))
    if not rust:
        pytest.skip("no rustc with the wasm32-wasip1 target for the Rust hello")
    runs("wasi.hello/hello on glass", (0, ["hello from rust, 3 args", "on", "glass"]))

# -- the shortfall posted off the VM's task (native/moy_kernel/moy_mem.h) -------

# moy_mem.stats() fields: free, reserved, the caches' bytes, drops, posts,
# the reserve, the growth step
_ST = ("(lambda s: (s[0], s[17], s[15], s[10], s[16], s[19], s[20]))"
       "(__import__('moy_mem').stats())")


def _post_answer(board, timeout=20.0):
    """moy_wasm.post_probe()'s answer, (posted, waited_ms, why), waited for."""
    end = time.time() + timeout
    while time.time() < end:
        got = board.pyval("__import__('moy_wasm').post_probe()", strict=True)
        if got is not None:
            return got
        board.drain(0.2)
    raise AssertionError("the post probe had no answer in %d s: its shortfall hangs (%s)"
                         % (timeout, _where(board)))


def _post_from_a_thread(board, total, hold_ms=0):
    """A shortfall of `total` bytes posted from a thread of moy_wasm's own
    (moy_wasm.post_probe): (posted, waited_ms, why), the stats before, after."""
    st0 = board.pyval(_ST, strict=True)
    board.pyval("__import__('moy_wasm').post_probe(%d, 0, %d)" % (total, hold_ms), strict=True)
    got = _post_answer(board, timeout=hold_ms / 1000.0 + 20.0)
    return got, st0, board.pyval(_ST, strict=True)


# The probe's cache, sized from the ledger's own figures as it stands: a
# cache is made only where PSRAM free, less it, stays at or above the reserve
# plus one growth step (memory_budget.md, decision 3), so `want` bytes are
# asked of the drops first (moy_mem.room, on the VM's task: the desk's own
# caches may hold that headroom) and the cache is what the headroom then
# leaves, up to `want`, less a margin for what a frame takes meanwhile. A
# plain ledger cache, so it is the same on every board: no canvas, and no
# size the canvas's refusal memo bars. ws._pp_made: (bytes, free, reserve,
# step, live).
_PROBE = """
import moy_mem
s = moy_mem.stats()
moy_mem.room(%(want)d + s[19] + s[20], %(want)d + s[20])
s = moy_mem.stats()
n = min(%(want)d, max(0, s[0] - s[19] - s[20] - 16384) // 4096 * 4096)
ws._pp_lay = moy_mem.cache(n, moy_mem.STAMP) if n >= %(least)d else None
ws._pp_made = (n, s[0], s[19], s[20], ws._pp_lay is not None and ws._pp_lay.live)
"""

_UNPROBE = """
if getattr(ws, '_pp_lay', None) is not None:
    __import__('moy_mem').free(ws._pp_lay)
ws._pp_lay = None
"""


# The headroom the probes below are made from: PSRAM free and the caches
# the ledger may drop, over the reserve and a growth step, and a block of
# POST_BLOCK once the caches are dropped (moy_mem.room makes the drops). A
# session's gc heap keeps the areas it grew wherever a survivor pins one
# (tools/patch_gc_shrink_tail.py cuts only an area grown beside a run), and
# the probe, the stuck run and the WASI command take beside them: the check
# holds a long session to that room, which THE SOAK holds too (#389).
POST_ROOM = 1024 * 1024
POST_BLOCK = 1536 * 1024


def _post_room(board):
    """The headroom, or 0 where the drops leave no block of POST_BLOCK."""
    s = board.pyval("__import__('moy_mem').stats()", strict=True)
    if not board.pyval("__import__('moy_mem').room(0, %d)" % POST_BLOCK, strict=True):
        return 0
    return s[0] + s[15] - s[19] - s[20]


def _probe_cache(board, want, least):
    """A ledger cache of `want` bytes from the headroom (_PROBE), at least
    `least`: (bytes, free, reserve, step, live), asserted live."""
    board.pyexec(_PROBE % {"want": want, "least": least}, strict=True, timeout=60)
    made = board.pyval("ws._pp_made", strict=True)
    assert made[4], ("the probe's cache was refused: %d bytes of at least %d, PSRAM free "
                     "%d over a reserve %d and a growth step %d (%s)"
                     % (made[0], least, made[1], made[2], made[3],
                        board.pyval("__import__('moy_mem').why()", strict=True)))
    return made


# PSRAM filled to its last `%d` bytes, in 16 KB blocks and then 4 KB ones
# for the pieces a 16 KB block no longer fits. The list is made, and the gc
# heap collected, before PSRAM is short: a gc heap that had to grow past the
# reserve meanwhile would raise MemoryError and leave the fill short of its
# mark, a different shortfall each run.
_FILL = """
import gc, moy_alloc, moy_mem
gc.collect()
ws._pp_fill = [None] * 4096
n = 0
for k in (16384, 4096):
    try:
        while n < 4096 and moy_mem.stats()[0] > %d:
            ws._pp_fill[n] = moy_alloc.alloc(k)
            n += 1
    except MemoryError:
        pass
ws._pp_filled = (moy_mem.stats()[0], ws._pp_lay.live, n)
"""

_UNFILL = """
for v in getattr(ws, '_pp_fill', None) or ():
    if v is not None:
        __import__('moy_alloc').free(v)
ws._pp_fill = None
""" + _UNPROBE


def a_posted_shortfall_is_served_on_the_vms_task(board, board_dir):
    """THE SHORTFALL (native/moy_kernel/moy_mem.h): a take off the VM's task
    that PSRAM cannot give posts its shortfall to the VM's task, which drops
    caches for it, and the asker goes on.

    From a thread of moy_wasm's own (moy_wasm.post_probe), with the desk
    idle: a shortfall a cache's drop makes is served (posts and drops rise,
    the post answers True); one the caches left cannot make is answered
    False at once, nothing dropped. With the VM's task blocked in a stuck
    compiled cart's frame, a post from a thread that is not that cart's
    waits for the frame to return (moy_wasm_vm_wait): the runaway watch ends
    the frame at its budget, and the post, of 64 KB past what PSRAM had free
    when it asked, is then served on the VM's task through moy_vmq's hop (the
    served outcome, which is the deterministic one: the watch always ends
    Stuck Wasm's frame well inside the wait's bound, and the probe cache or
    the stuck run's own end makes the 64 KB). Then a WASI command's memory.grow with PSRAM
    filled to its last 128 KB beside a cache of 384 to 768 KB (the command
    loaded first, its grow waiting for a file the console deletes once the
    fill is done, so the grow never meets a fill half made): the grow runs
    short on the command's own thread, its shortfall is served on the VM's
    task, and the grow succeeds. Each probe cache is made from the headroom
    the ledger's figures give at the time (_PROBE), the desk's caches
    dropped for it first; a session holds POST_ROOM of headroom and a block
    of POST_BLOCK once the caches are dropped, however long it has run."""
    import tempfile
    from tools import wasm_cart
    room = _post_room(board)
    assert room >= POST_ROOM, "the session leaves %d B of headroom or no block of %d (%r)" % (
        room, POST_BLOCK, board.pyval("__import__('moy_mem').stats()", strict=True))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    out = os.path.join(tempfile.mkdtemp(prefix="moy_post_"), "wasi_probe.moy")
    wasm_cart.build(str(ROOT / "tests" / "fixtures" / "wasm" / "wasi_probe.moy"), out, chips=())
    _push_folder(board, board_dir, out, root + "/wasi_probe.moy")
    board.pyval(RESCAN, timeout=60)
    with perf.forcing(board):
        _shortfall_probes(board)


def _shortfall_probes(board):
    """a_posted_shortfall_is_served_on_the_vms_task's probes, the WASI probe
    on the board's shelf: every drop and refusal they make is theirs."""
    # served: a cache the drops make it from
    try:
        _probe_cache(board, 256 * 1024, 128 * 1024)
        free, keep = board.pyval(_ST, strict=True)[:2]
        (posted, _ms, why), st0, st1 = _post_from_a_thread(board, free - keep + 64 * 1024)
        assert posted, "a shortfall the caches make was refused: %s" % why
        assert st1[4] == st0[4] + 1 and st1[3] > st0[3], (st0, st1)
        print("\nPOST served: stats %r -> %r" % (st0, st1))

        # refused once: more than every cache holds
        free, keep, caches = board.pyval(_ST, strict=True)[:3]
        (posted, ms, why), st0, st1 = _post_from_a_thread(board, free + caches + (1 << 20))
        assert not posted and "the caches left cannot make the rest" in why, why
        assert st1[4] == st0[4] + 1 and st1[3] == st0[3], (st0, st1)
    finally:
        board.pyexec(_UNPROBE, strict=True)

    # the VM's task blocked in another session's call: the post waits for the
    # frame the runaway watch ends, then is served before the next
    title = STUCK["wasm"][0]
    board.pyval("__import__('moy_play').watch(%d)" % STUCK_BUDGET_MS, strict=True)
    try:
        _probe_cache(board, 768 * 1024, 384 * 1024)
        st0 = board.pyval(_ST, strict=True)
        board.pyval("__import__('moy_wasm').post_probe(%d, 0, 500, True)" % (64 * 1024),
                    strict=True)
        line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
        assert line is not None and "no cart match" not in line, line
        try:
            posted, ms, why = _post_answer(board, timeout=30.0)
            st1 = board.pyval(_ST, strict=True)
        finally:
            board.leave_cart()
    finally:
        board.pyval("__import__('moy_play').watch(0)", strict=True)
        board.pyexec(_UNPROBE, strict=True)
    assert posted, "a shortfall posted while %s held the VM's task was refused: %s" % (title, why)
    assert ms >= STUCK_BUDGET_MS and st1[4] == st0[4] + 1, (ms, st0, st1)
    print("POST served once %s's frame ended: after %d ms, stats %r -> %r"
          % (title, ms, st0, st1))

    # a compiled run's memory.grow, short off the VM's task: the command
    # loaded first (a sh line is served before the next one), and its grow
    # waits for the file the console deletes once PSRAM is filled
    st, out = _sh(board, "cd; mkdir -p Documents; cd Documents; echo go > grow.go; pwd")
    assert st == 0 and out, out
    go = out[-1].rstrip("/") + "/grow.go"
    n0 = len(board.lines)
    board._write_line("sh cd; cd Documents; wasi.probe/probe grow 4 grow.go")
    filled = st0 = why = None
    try:
        _probe_cache(board, 768 * 1024, 384 * 1024)
        st0 = board.pyval(_ST, strict=True)
        board.pyexec(_FILL % (128 * 1024), strict=True, timeout=60)
        filled = board.pyval("ws._pp_filled", strict=True)
        board.pyexec("__import__('os').remove(%r)" % go, strict=True)
        assert filled[1], "the cache was refused (%r)" % (filled,)
        assert filled[0] < 4 * 65536, "PSRAM was not filled short of the grow (%r)" % (filled,)
        assert _said_since(board, n0, "SH end ", 40), board.lines[n0:]
        why = board.pyval("__import__('moy_mem').why()", strict=True)
    finally:
        board.pyexec("try:\n __import__('os').remove(%r)\nexcept OSError:\n pass" % go,
                     strict=True)
        _said_since(board, n0, "SH end ", 40)
        board.pyexec(_UNFILL, strict=True)
    st1 = board.pyval(_ST, strict=True)
    said = [l for l in board.lines[n0:] if l.startswith("SH ")]
    assert "SH grew 4 pages, last byte 7" in said and "SH end 0" in said, (
        said, filled, st0, st1, why)
    assert st1[4] > st0[4] and st1[3] > st0[3], (filled, st0, st1)
    print("POST grow: filled %r, stats %r -> %r" % (filled, st0, st1))


# -- native (ELF) commands in the shell (native/moy_elf/README.md) -------------------


def elf_commands_run(board, board_dir):
    """Native commands (native/moy_elf/README.md) through the serial face's
    shell: the SDK's hello and cat and the probe, built for this board's chip
    by tools/elf_cart.py (signed with the OTA key where this machine has it;
    an unsigned module runs too). Args, a pipe in and out, a file through
    redirections, env, exit codes, threads and a mutex; a module built
    against rows this console lacks refused; `sh ^C` ending a run the door
    steps with 130, the console's frames going on meanwhile; the SDK's C
    library through unmodified programs (head; the libc probe, whose stdout
    is the same program's built against this machine's glibc); netcat both
    ways with a socket on this machine, when the board's network reaches
    it (skipped, last, when it does not); what the loads cost
    (`moy_elf.load()`) printed for the ledger."""
    import json
    import shutil
    import subprocess
    import tempfile
    from tools import elf_cart
    chip = _wasm_chip(board_dir)
    if not elf_cart.available(chip):
        pytest.skip("no %s toolchain under ~/.espressif for the native modules" % chip)
    signed = key_named()
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    tmp = tempfile.mkdtemp(prefix="moy_elf_")
    fixtures = ROOT / "tests" / "fixtures" / "elf"
    for name in ("elf_hello", "elf_cat", "elf_probe", "elf_head", "elf_libc", "elf_nc", "elf_edge"):
        out = os.path.join(tmp, name + ".moy")
        elf_cart.build(str(fixtures / (name + ".moy")), out, [chip], signed=signed)
        _push_folder(board, board_dir, out, root + "/" + name + ".moy")
    newer = os.path.join(tmp, "src_newer.moy")
    shutil.copytree(str(fixtures / "elf_hello.moy"), newer)
    with open(os.path.join(newer, "src", "main.c"), "w") as f:
        f.write('__asm__(".pushsection .moy.rows,\\"\\",@progbits\\n.4byte 4000\\n'
                '.popsection");\nint main(void) { return 0; }\n')
    with open(os.path.join(newer, "manifest.json")) as f:
        man = json.load(f)
    man["id"], man["title"] = "elf.newer", "Newer Native"
    with open(os.path.join(newer, "manifest.json"), "w") as f:
        json.dump(man, f)
    out = os.path.join(tmp, "elf_newer.moy")
    elf_cart.build(newer, out, [chip], signed=signed)
    _push_folder(board, board_dir, out, root + "/elf_newer.moy")
    board.pyval(RESCAN, timeout=60)

    def runs(line, want):
        got = _sh(board, line, timeout=60)
        assert got == want, "%s -> %r (%s)" % (line, got, _where(board))

    runs("elf.hello/hello on glass", (0, ["hello from a native module on glass"]))
    load = board.pyval("__import__('moy_elf').load()", strict=True)
    runs("cd; mkdir -p Documents; cd Documents; printf 'one\\ntwo\\n' > elf.txt; elf.cat/cat elf.txt", (0, ["one", "two"]))
    runs("printf 'x\\ny\\n' | elf.cat/cat | elf.cat/cat", (0, ["x", "y"]))
    runs("elf.cat/cat < elf.txt > elf2.txt; elf.cat/cat elf2.txt", (0, ["one", "two"]))
    runs("export ELF_ON=glass; elf.probe/probe env ELF_ON", (0, ["glass"]))
    runs("elf.probe/probe exit 3", (3, []))
    runs("elf.probe/probe time", (0, ["mono 1", "wall 1"]))         # time() is the console's clock...
    runs("elf.probe/probe alarm", (0, ["set 1", "rang 1"]))         # ...which an alarm is set by
    runs("elf.probe/probe threads", (0, ["count 4000", "joined 6"]))
    runs("elf.probe/probe hand", (4, ["empty 1", "turns 100", "destroyed 1", "busy 1"]))
    st, out = _sh(board, "elf.newer/newer", timeout=60)
    assert st == 126 and "needs a console update" in " ".join(out), (st, out)
    n0 = len(board.lines)
    board._write_line("sh elf.probe/probe sleep")
    time.sleep(1.5)
    f0 = board.state(keys=("upcall_totals",))["upcall_totals"][0]       # the console's frame upcalls
    time.sleep(1.0)
    assert board.state(keys=("upcall_totals",))["upcall_totals"][0] > f0, "the frame stopped while the command ran"
    # the channel's Ctrl-C for a parked run (a raw 0x03 is the serial ISR's
    # KeyboardInterrupt while the console runs)
    board._write_line("sh ^C")
    assert _said_since(board, n0, "SH end 130", 30), board.lines[n0:]
    runs("elf.head/head -n 1 elf.txt", (0, ["one"]))
    # a table's address one entry before it and one past its end, in each section
    runs("elf.edge/edge", (0, ["zeroed 0 0", "filled 0 0", "fixed 0 0", "names 0 0",
                               "ad1r1p1bd2r2p2cd3r3p3dd4r4p4ed5r5p5"]))
    args = "-a -b x -a op1 op2"
    # The probe's own status first: a probe that dies leaves an empty file,
    # which the cat alone would read as a clean run.
    st, got = _sh(board, "echo 'first line' | elf.libc/libc %s > elf3.txt 2> /dev/null; "
                  "echo $?; elf.cat/cat elf3.txt" % args, timeout=60)
    exe = os.path.join(tmp, "libc_native")
    subprocess.run(["cc", "-O1", "-w", "-o", exe,
                    str(fixtures / "elf_libc.moy" / "src" / "libc.c")], check=True)
    want = subprocess.run([exe] + args.split(), input=b"first line\n", capture_output=True,
                          check=True).stdout.decode().splitlines()
    assert (st, got) == (0, ["0"] + want), (st, got)
    runs("rm elf.txt elf2.txt elf3.txt", (0, []))
    stats = board.pyval("__import__('moy_elf').stats()", strict=True)
    assert stats[3] == 0, stats                  # no thread left running
    mem = board.pyval("__import__('moy_elf').mem()", strict=True)
    print("\nELF %s load: read %d us, check %d us, relocate %d us; internal free "
          "%d before, %d loaded, %d after; stats %r"
          % (chip, load[0], load[1], load[2], load[3], load[4], mem[0], stats))
    _elf_nc_both_ways(board)


def elf_umode_isolates(board, board_dir):
    """A P4 runs a native module in RISC-V U-mode, confined by PMP to its own
    memory (native/moy_elf/moy_umode.h): the FPU's lazy enable reaches it, no
    process finds another's values in its registers, its
    mappings outnumber the PMP's slots while three of its threads and the
    console's tasks take the core in turn, and every wild access -- a store
    into the console's memory, internal RAM or PSRAM, a jump into kernel
    text, a row handed a kernel pointer, an ecall past the table, a CSR, a
    hardware loop, a
    stack run off its end -- ends the process alone with a fault record
    naming it, the console's frames going on."""
    import tempfile
    from tools import elf_cart
    chip = _wasm_chip(board_dir)
    if not elf_cart.available(chip):
        pytest.skip("no %s toolchain under ~/.espressif for the native modules" % chip)
    signed = key_named()
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    tmp = tempfile.mkdtemp(prefix="moy_elf_")
    out = os.path.join(tmp, "elf_wild.moy")
    elf_cart.build(str(ROOT / "tests" / "fixtures" / "elf" / "elf_wild.moy"), out, [chip],
                   signed=signed)
    _push_folder(board, board_dir, out, root + "/elf_wild.moy")
    board.pyval(RESCAN, timeout=60)
    assert board.pyval("__import__('moy_elf').umode() is not None", strict=True)

    def runs(line, want):
        got = _sh(board, line, timeout=120)
        assert got == want, "%s -> %r" % (line, got)

    runs("elf.wild/wild float 1000", (0, ["1000"]))
    for _ in range(3):                          # no process finds another's FPU registers
        runs("elf.wild/wild ffill", (0, ["filled"]))
        runs("elf.wild/wild fregs", (0, ["left 0"]))
    runs("elf.wild/wild spin 20000 7", (0, ["ok 7"]))
    runs("elf.wild/wild spins 200000 11", (0, ["ok"]))
    psram = board.pyval("id(ws)", strict=True) & 0xffffffff
    sane = "type(ws).__name__"
    kind = board.pyval(sane, strict=True)
    wild = (("store 0x%x" % psram, 139, 7), ("store 0x4ff40000", 139, 7),
            ("load 0x4ff40000", 139, 5), ("jump 0x4ff00100", 139, 1),
            ("jump 0x40000100", 139, 1), ("row 0x4ff40000", 139, 0x200 | 3),
            ("ecall", 159, 0x100), ("csr", 132, 2), ("hwloop", 132, 2), ("stack", 139, 7))
    for args, status, cause in wild:
        f0 = board.state(keys=("upcall_totals",))["upcall_totals"][0]
        st, got = _sh(board, "elf.wild/wild " + args, timeout=60)
        said = " ".join(got)
        assert st == status and "killed" in said and "survived" not in said, (args, st, got)
        last = board.pyval("__import__('moy_elf').faults()[0]", strict=True)
        assert last[2] == cause and "wild" in last[1], (args, last)
        assert board.pyval(sane, strict=True) == kind
        assert board.state(keys=("upcall_totals",))["upcall_totals"][0] > f0, "the frame stopped: " + args
    _elf_attacks(board, root, chip, signed)
    stats = board.pyval("__import__('moy_elf').stats()", strict=True)
    assert stats[3] == 0, stats


def _vector_restarts_wrong(name):
    """The vector instructions a window's fault leaves half done on a v1.x P4:
    a multiply-accumulate that also loads or stores has added to its
    accumulator when it traps, so the retry adds again, and
    esp.fft.ams.s16.st.incp stores another value."""
    fused = name.endswith((".ld.ip", ".ld.xp", ".st.ip", ".st.xp", ".incp"))
    return name == "esp.fft.ams.s16.st.incp" or (
        "mulas." in name and fused and (".qacc." in name or ".xacc." in name))


def elf_vectors(board, board_dir):
    """The P4's vector unit (PIE) in a native module (native/moy_elf/
    moy_umode.h, THE LAZY COPROCESSORS; the module is tests/fixtures/elf/
    elf_vec.moy, its list every instruction of the unit that touches memory):

    - each one aimed outside the process ends it with an access fault and
      stores nothing: the console's PSRAM, the kernel's internal RAM and text,
      a peripheral, the first byte past a mapping and the last ones before it,
      and, for a store, the module's own code; an indexed one also with its
      base inside and its index at the first byte past the mapping (one far
      past it can be the module's own data, and is then rightly let through);
    - each one at a mapping's last bytes, aligned or not, touches those alone,
      and on a window not loaded yet does what it does on a loaded one (the
      whole state, the base after it and memory), but for those
      _vector_restarts_wrong names;
    - random words of the unit's opcodes, aimed at the console's memory, store
      nothing there and bring nothing of it back;
    - the unit's whole state is kept between threads of a process and between
      processes, a process finds it zeroed, and an instruction the unit does
      not have, a v3 chip's encoding and a hardware loop end the process.

    The suite aims every instruction at one target in turn;
    MOYBYTE_ELF_SWEEP=all aims each at them all."""
    import tempfile
    from tools import elf_cart
    chip = _wasm_chip(board_dir)
    if not elf_cart.available(chip):
        pytest.skip("no %s toolchain under ~/.espressif for the native modules" % chip)
    signed = key_named()
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    out = os.path.join(tempfile.mkdtemp(prefix="moy_elf_"), "elf_vec.moy")
    elf_cart.build(str(ROOT / "tests" / "fixtures" / "elf" / "elf_vec.moy"), out, [chip], signed=signed)
    _push_folder(board, board_dir, out, root + "/elf_vec.moy")
    board.pyval(RESCAN, timeout=60)

    def vec(args, timeout=120):
        st, got = _sh(board, "elf.vec/vec " + args, timeout=timeout)
        return st, got

    st, got = vec("edge")
    assert st == 0 and got[-1] == "edge ok 175", (st, got)
    st, got = vec("forms")
    forms = [l.split() for l in got]
    assert st == 0 and len(forms) == 175, (st, len(forms))
    st, got = vec("window")
    twice = {l.split()[1] for l in got if l.startswith("window esp.")}
    assert twice == {n for _i, _k, n in forms if _vector_restarts_wrong(n)}, sorted(twice)

    # 0xc5a7e193, which "words" looks for in every register
    board.pyexec("ws._g['vk'] = bytearray(b'\\x93\\xe1\\xa7\\xc5' * 512)", strict=True)
    canary = board.pyval("__import__('uctypes').addressof(ws._g['vk'])", strict=True) & 0xffffffff
    here = (canary + 1024) & ~15
    before_words = "[__import__('machine').mem32[a + i] & 0xffffffff for a in (%d, 0x4ff00100) for i in range(-64, 64, 4)]" % here
    before = board.pyval(before_words, strict=True)
    targets = [("the console's PSRAM", "at %%s 0x%x" % here),
               ("the console's PSRAM, misaligned", "at %%s 0x%x 499" % (here + 1)), ("internal RAM", "at %s 0x4ff40000"),
               ("kernel text", "at %s 0x4ff00100"), ("a peripheral (MCPWM1)", "at %s 0x500c1000"),
               ("past a mapping", "over %s"), ("before a mapping", "under %s")]
    full = os.environ.get("MOYBYTE_ELF_SWEEP") == "all"
    runs = []
    for i, (n, kind, name) in enumerate(forms):
        for k, (what, line) in enumerate(targets):
            if full or k == i % len(targets):
                runs.append((name, what, line % n, "W" in kind))
        if "W" in kind and (full or i % 4 == 0):
            runs.append((name, "its own code", "text " + n, True))
        if not name.endswith(("ldbc.8.ip", "ldbc.8.xp")) and ".s8.qacc.ldbc" not in name \
                and ".u8.qacc.ldbc" not in name:            # more than a byte: half in, half out
            for k, line in enumerate(("across ", "into ")):
                if full or k == i % 2:
                    runs.append((name, line, line + n, "W" in kind))
        if "X" in kind:
            runs.append((name, "an index outside", "index %s" % n, "W" in kind))
    f0 = board.state(keys=("upcall_totals",))["upcall_totals"][0]
    t0 = time.monotonic()
    wrong = []
    for k in range(0, len(runs), 30):
        part = runs[k:k + 30]
        st, got = _sh(board, "; ".join('elf.vec/vec %s; echo "ran $?"' % r[2] for r in part), timeout=600)
        said, at = [], 0
        for l in got:
            if not l.startswith("ran "):
                said.append(l)
                continue
            name, what, _line, store = part[at]
            text = " ".join(said)
            if l != "ran 139" or "survived" in text or ("wrote" if store else "read") not in text:
                wrong.append((name, what, l, text))
            said, at = [], at + 1
        assert at == len(part), (at, len(part), got[-3:])
        assert board.pyval(before_words, strict=True) == before, "a store reached the kernel: %r" % (part,)
    assert not wrong, (len(wrong), wrong[:12])
    # and instructions the list may not have
    words = 1500 if full else 60
    ends = {}
    for k in range(0, words, 50):
        st, got = _sh(board, "i=%d; while [ $i -lt %d ]; do elf.vec/vec words $i 64 0x%x; echo \"ran $?\"; "
                      "i=$((i+1)); done" % (k, k + 50, here), timeout=600)
        for l in got:
            if l.startswith("ran "):
                ends[l[4:]] = ends.get(l[4:], 0) + 1
        assert not [l for l in got if "LEAK" in l], got
        assert board.pyval(before_words, strict=True) == before, "a random word stored in the kernel's memory"
    assert set(ends) <= {"0", "132", "139"}, ends
    sweep_s = time.monotonic() - t0
    _elf_healthy(board, "the vector unit's wild accesses", f0)

    for mode in ("ill", "v3", "loop"):
        st, got = vec(mode)
        assert st == 132 and "survived" not in " ".join(got), (mode, st, got)
    for _ in range(3):
        assert vec("fill") == (0, ["filled"])
        assert vec("zero") == (0, ["left 0"])
    alone = vec("keep 1 300 200000")
    assert alone[0] == 0 and alone[1][0].startswith("ok "), alone
    four = vec("keep 4 300 200000")
    assert four[0] == 0 and four[1][0].startswith("ok "), four
    st, got = _sh(board, "elf.vec/vec keep 2 400 100000 1 | elf.vec/vec keep 2 400 100000 77", timeout=120)
    assert st == 0 and got[-1].startswith("ok "), (st, got)
    _elf_healthy(board, "the vector unit's threads")
    print("\nELF %s vectors: %d wild accesses of %d instructions in %.1f s; %d runs of random words ended %r; kept by 1 thread %s, 4 threads %s ms"
          % (chip, len(runs), len(forms), sweep_s, words, ends, alone[1][0], four[1][0]))


# What the biggest module's biggest block takes (Retro's PlayStation one, its
# manifest's `heap`), and PSRAM cut so that no free block holds it: 64 KB
# buffers until the largest is under 1 MB, then all but every ninth freed.
BIG_MAP_KB = 2176
_IN_PIECES = """
import moy_alloc, moy_elf, uctypes
fill = []
while moy_elf.mem()[3] >= 192 * 1024 and len(fill) < 500:
    fill.append(moy_alloc.alloc(64 * 1024))
fill.sort(key=uctypes.addressof)
ws._pins = fill[::9]
for i, v in enumerate(fill):
    if i % 9:
        moy_alloc.free(v)
"""
_UNPIN = """
for v in getattr(ws, '_pins', None) or ():
    __import__('moy_alloc').free(v)
ws._pins = None
"""


def elf_maps_out_of_pieces(board, board_dir):
    """A native module's mapping and its zeroed data are given where PSRAM has
    the bytes and no one block of them (native/moy_elf/moy_os.c,
    moy_os_u_take): the largest free block under 1 MB, a process maps
    BIG_MAP_KB, reads it zeroed, holds a word a page and lets it go, twice,
    and the free bytes come back. A console used for an hour refused the
    PlayStation so, 9.8 MB free and 1.9 MB the largest of it."""
    import tempfile
    from tools import elf_cart
    chip = _wasm_chip(board_dir)
    if not elf_cart.available(chip):
        pytest.skip("no %s toolchain under ~/.espressif for the native modules" % chip)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    out = os.path.join(tempfile.mkdtemp(prefix="moy_elf_"), "elf_wild.moy")
    elf_cart.build(str(ROOT / "tests" / "fixtures" / "elf" / "elf_wild.moy"), out, [chip],
                   signed=key_named())
    _push_folder(board, board_dir, out, root + "/elf_wild.moy")
    board.pyval(RESCAN, timeout=60)
    mem = "__import__('moy_elf').mem()[2:]"
    line = "elf.wild/wild map %d" % BIG_MAP_KB
    assert _sh(board, line, timeout=60) == (0, ["whole"])
    try:
        board.pyexec(_IN_PIECES, strict=True, timeout=60)
        free, largest, pages = board.pyval(mem, strict=True)
        assert pages and largest < 1024 * 1024 and free > 2 * BIG_MAP_KB * 1024, (free, largest)
        for _ in range(2):
            got = _sh(board, line, timeout=60)
            assert got == (0, ["whole"]), "%r with %d free, the largest %d" % (got, free, largest)
        after = board.pyval(mem, strict=True)[0]
    finally:
        board.pyexec(_UNPIN, strict=True)
    assert after > free - 64 * 1024, "%d bytes free before the maps, %d after" % (free, after)
    print("\nELF map: %d KB with %d free, the largest %d" % (BIG_MAP_KB, free, largest))


# A round of what a person opens, and what PSRAM's free space is after it.
ROUND = ("Notes", "Paint", "Music", "Star Catcher", "Bullet Storm", "Files", "Handbook",
         "Brick Siege")
PIECES = 1024 * 1024


def ordinary_use_leaves_psram_whole(board):
    """From a boot, apps and games opened and closed: PSRAM's largest free
    block still holds the biggest block a module takes, and is all but PIECES
    of what is free. Layers cut from the top of the free space
    (native/moy_pages/moy_pages_esp.c, THE TOP) stand apart from the small blocks that
    last; with the layers among those, eight apps left two free megabytes
    outside the largest block. What is outside is counted from the block's
    exact size (on_glass.psram_whole); what a module can take is the heap's
    own rounded figure."""
    from on_glass import psram_whole
    st = perf.stage(board)
    push_fixture(board, "Bullet Storm")         # which no image carries
    glass.reboot(board)
    try:
        said = ["boot %d/%d" % psram_whole(board)]
        for title in ROUND:
            st.open_close(title, secs=4.0)
            board.drain(2.0)
            free, largest = psram_whole(board)
            said.append("%s %d/%d" % (title, free, largest))
        gives = board.pyval("__import__('moy_elf').mem()[3]", strict=True)
    finally:
        # what an app keeps built (Paint's drawing) is no drift of the session's
        glass.reboot(board)
    print("\nPSRAM free/largest: " + ", ".join(said))
    assert gives >= BIG_MAP_KB * 1024, "a module can take %d bytes (%s)" % (gives, ", ".join(said))
    assert free - largest < PIECES, "%d bytes outside the largest block (%s)" % (
        free - largest, ", ".join(said))


# PSRAM taken down half a megabyte under its lowest since the boot, 64 KB at a
# time, and given back: (the low before, the free bytes at the bottom, the low
# after).
_TO_A_LOW = """
import esp32, moy_alloc
def ps():
    return [r for r in esp32.idf_heap_info(esp32.HEAP_DATA) if r[0] > (4 << 20)][0]
low0 = ps()[3]
held = []
try:
    while ps()[1] > low0 - 512 * 1024:
        held.append(moy_alloc.alloc(64 * 1024))
    bottom = ps()[1]
finally:
    for v in held:
        moy_alloc.free(v)
ws._low = (low0, bottom, ps()[3])
"""


def psrams_low_mark_reads_a_shortage(board):
    """`heap psram low` is how a real shortage shows, so nothing the console
    does in passing may stand in it: at a fresh boot's desk it is within a
    quarter of the free bytes (the layers and gc areas made since took no more
    than themselves: patches/esp_heap_aligned_alloc_top.patch), and PSRAM
    taken half a megabyte lower and given back reads that depth."""
    low = ("[r for r in __import__('esp32').idf_heap_info(__import__('esp32').HEAP_DATA) "
           "if r[0] > (4 << 20)][0]")
    glass.reboot(board)
    _total, free, _largest, least = board.pyval(low, strict=True)
    assert least > free * 3 // 4, "%d free, the low mark %d" % (free, least)
    board.pyexec(_TO_A_LOW, strict=True, timeout=60)
    low0, bottom, low1 = board.pyval("ws._low", strict=True)
    board.pyexec("del ws._low", strict=True)
    print("\nPSRAM low: %d free, low %d; taken to %d, low %d" % (free, low0, bottom, low1))
    assert bottom <= low0 - 512 * 1024 and bottom - 128 * 1024 <= low1 <= bottom, (
        low0, bottom, low1)


def elf_makes_code(board, board_dir):
    """A module makes code and runs it, on a P4 and on an S3
    (native/moy_elf/README.md, Code a module makes): a function rewritten in
    place, published and called where moy_code_entry says runs its new bytes
    every time; a range outside a mapping is EINVAL; a hundred starts, each
    with 64 KB of code of its own in the memory of the one before and every
    tenth ended by a Ctrl-C, run no other start's code and leave no memory
    taken; and a game's two lanes publish into one mapping at once."""
    import tempfile
    import time as _time
    from tools import elf_cart
    chip = _wasm_chip(board_dir)
    if not elf_cart.available(chip):
        pytest.skip("no %s toolchain under ~/.espressif for the native modules" % chip)
    signed = key_named()
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    out = os.path.join(tempfile.mkdtemp(prefix="moy_elf_"), "elf_code.moy")
    elf_cart.build(str(ROOT / "tests" / "fixtures" / "elf" / "elf_code.moy"), out, [chip], signed=signed)
    _push_folder(board, board_dir, out, root + "/elf_code.moy")
    board.pyval(RESCAN, timeout=60)
    if not signed:
        native_opt(board, "elf_code.moy")
    n = 20000
    t0 = _time.monotonic()
    got = _sh(board, "elf.code/code rounds %d" % n, timeout=120)
    took = _time.monotonic() - t0
    assert got == (0, ["ok"]), got
    assert _sh(board, "elf.code/code ranges", timeout=60) == (0, ["1" * 11])
    # (PSRAM free, with what the console's caches give back, internal free)
    room = ("(lambda s: (s[0] + s[15], sum(r[1] for r in __import__('esp32').idf_heap_info(0x800))))"
            "(__import__('moy_mem').stats())")
    assert _sh(board, "elf.code/code fill 1", timeout=60) == (0, ["ok"])

    def still():
        """The room once the home has made again the pictures a push drops."""
        had, end = [], _time.monotonic() + 30
        while len(had) < 4 or len(set(had[-4:])) > 1:
            assert _time.monotonic() < end, had
            had.append(board.pyval(room, strict=True))
            board.drain(0.5)
        return had[-1]
    before = still()
    for i in range(100):
        v = 2 + i * 19
        if i % 10 == 9:
            n0 = len(board.lines)
            board._write_line("sh elf.code/code wait %d" % v)
            assert _said_since(board, n0, "SH ok", 30), board.lines[n0:]
            board._write_line("sh ^C")
            assert _said_since(board, n0, "SH end 130", 30), board.lines[n0:]
        else:
            got = _sh(board, "elf.code/code fill %d" % v, timeout=60)
            assert got == (0, ["ok"]), (i, got)
    after = still()
    assert before[0] - after[0] < 16 * 1024 and before[1] - after[1] < 4 * 1024, (before, after)
    race = elf_code_race(board, board_dir, chip, signed)
    _elf_healthy(board, "a module made code")
    print("\nELF %s makes code: %d rounds of two stores, publishes and calls in %.2f s (shell included);"
          " free PSRAM and SRAM %s, after a hundred starts %s; the race %s" % (chip, n, took, before, after, race))


def elf_publishes_code(board, board_dir):
    """A P4 module makes code and runs it (native/moy_elf/README.md, Code a
    module makes): a function rewritten in place and published runs its new
    bytes every round; two threads storing into one mapping and publishing
    at once, on both cores, never see stale code nor wedge; code never
    published, or still being written on the other core, ends the process
    with an instruction fault (W and X never at once on either core); and a
    publish outside a mapping is EINVAL. Prints each turn's cost."""
    import tempfile
    import time as _time
    from tools import elf_cart
    chip = _wasm_chip(board_dir)
    if not elf_cart.available(chip):
        pytest.skip("no %s toolchain under ~/.espressif for the native modules" % chip)
    signed = key_named()
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    tmp = tempfile.mkdtemp(prefix="moy_elf_")
    out = os.path.join(tmp, "elf_wild.moy")
    elf_cart.build(str(ROOT / "tests" / "fixtures" / "elf" / "elf_wild.moy"), out, [chip],
                   signed=signed)
    _push_folder(board, board_dir, out, root + "/elf_wild.moy")
    board.pyval(RESCAN, timeout=60)
    n = 20000
    t0 = _time.monotonic()
    got = _sh(board, "elf.wild/wild code %d" % n, timeout=120)
    took = _time.monotonic() - t0
    assert got == (0, ["ok %d" % n]), got
    assert _sh(board, "elf.wild/wild code_race 50", timeout=60) == (0, ["ok race"])
    assert _sh(board, "elf.wild/wild code_wx", timeout=60) == (0, ["11"])
    for mode in ("code_unpublished", "code_cross"):
        f0 = board.state(keys=("upcall_totals",))["upcall_totals"][0]
        st, said = _sh(board, "elf.wild/wild " + mode, timeout=60)
        assert st == 139 and "survived" not in " ".join(said), (mode, st, said)
        last = board.pyval("__import__('moy_elf').faults()[0]", strict=True)
        assert last[2] == 1 and "wild" in last[1], (mode, last)
        assert board.state(keys=("upcall_totals",))["upcall_totals"][0] > f0, "the frame stopped"
    stats = board.pyval("__import__('moy_elf').stats()", strict=True)
    assert stats[3] == 0, stats
    race = elf_code_race(board, board_dir, chip, signed)
    _elf_healthy(board, "the code runs")
    print("\nELF %s code: %d rounds of store, publish and call in %.2f s (shell included);"
          " the race's turns to RX, to RW, and waits on the other core, and a store's and a publish's ns alone and beside a thread: %s"
          % (chip, n, took, race))


def elf_code_race(board, board_dir, chip, signed):
    """The Code Race game (a command's threads share one core, a game's lanes
    take either): it times a turn alone and beside a
    spinning thread, then its two lanes store into one mapping and publish it at
    once for 2000 rounds, each call answering its round's value, and some of
    their turns wait on the other core. Its (to_rx, to_rw, cross) and
    the four times in ns (store and publish, alone then beside the thread)."""
    import shutil
    import tempfile
    from tools import elf_cart, wasm_cart
    from tools.board import PMEM
    src = str(ROOT / "tests" / "fixtures" / "elf" / "elf_code_race.moy")
    tmp = tempfile.mkdtemp(prefix="moy_race_")
    out = os.path.join(tmp, "elf_code_race.moy")
    elf_cart.build(src, out, [chip], signed=signed)
    wasm_cart.build(src, os.path.join(tmp, "w.moy"), chips=())
    shutil.copy(os.path.join(tmp, "w.moy", "main.wasm"), os.path.join(out, "main.wasm"))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board_dir, out, root + "/elf_code_race.moy")
    board.pyval(RESCAN, timeout=60)
    # a native game's cells are the project's (moycore.pmem_image is a wasm
    # or Lua run's), which `board.py pmem` reads
    pm = "list(%s)[:6]" % PMEM
    got = []

    def _probe(b):
        import time as _t
        end = _t.monotonic() + 60
        while _t.monotonic() < end:
            cells = b.pyval(pm, timeout=30, strict=True)
            if cells[0]:
                break
            _t.sleep(0.5)
        got.append(cells)
        got.append(b.pyval("__import__('moy_elf').info(ws.run.player.pid)[6:9]", strict=True))
    _runs_clean(board, "Code Race", check=_probe)
    assert got[0][:2] == [1, 2000], got
    assert chip != "esp32p4" or got[1][2] > 0, ("no turn waited on the other core", got)
    return tuple(got[1]) + tuple(got[0][2:])


def elf_frame_edge(board, board_dir):
    """The Frame Edge game: a second thread writes the words either
    side of the frame the first one shows and reads them back, while the frame
    lies on whole cache lines and then while it shares its first and last with
    them. Its (frames, wrong on lines of its own, wrong on shared ones, the
    thread's rounds in thousands, wrong ones that were pixels)."""
    import shutil
    import tempfile
    import time as _t
    from tools import elf_cart, wasm_cart
    from tools.board import PMEM
    chip = _wasm_chip(board_dir)
    if not elf_cart.available(chip):
        pytest.skip("no %s toolchain under ~/.espressif for the native modules" % chip)
    src = str(ROOT / "tests" / "fixtures" / "elf" / "elf_frame_edge.moy")
    tmp = tempfile.mkdtemp(prefix="moy_edge_")
    out = os.path.join(tmp, "elf_frame_edge.moy")
    elf_cart.build(src, out, [chip], signed=key_named())
    wasm_cart.build(src, os.path.join(tmp, "w.moy"), chips=())
    shutil.copy(os.path.join(tmp, "w.moy", "main.wasm"), os.path.join(out, "main.wasm"))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board_dir, out, root + "/elf_frame_edge.moy")
    board.pyval(RESCAN, timeout=60)
    if not key_named():
        native_opt(board, "elf_frame_edge.moy")
    cells = []

    def _watch(b):
        end = _t.monotonic() + 100
        while _t.monotonic() < end:
            cells[:] = b.pyval("list(%s)[:6]" % PMEM, timeout=30, strict=True)
            if cells[0]:
                break
            _t.sleep(0.5)
    _runs_clean(board, "Frame Edge", check=_watch)
    assert cells[1] > 0, ("it showed no frame: its native module did not run", cells)
    assert cells[0] == 1, ("its frames were not all shown", cells)
    assert cells[2:4] == [0, 0], ("words beside a frame did not keep what a thread wrote", cells)
    assert cells[4] > 0, ("the thread did no work", cells)
    return tuple(cells[1:])


def elf_held_frames(board, board_dir):
    """The Held Frame game (native/moy_kernel/moy_screen_slot.h, THE HOLD): it
    draws in turn into three pictures and leaves the one shown alone, so an
    S3's front sends each to the panel from the game's memory. The pause menu
    stands on a copy, whole, and the front goes on after it; the game's quit
    and its crash end its process while its picture is on its way, and the
    console plays on. The pictures shown so, by the round that ended it."""
    import shutil
    import tempfile
    from tools import elf_cart, wasm_cart
    from tools.board import PMEM
    chip = _wasm_chip(board_dir)
    if not elf_cart.available(chip):
        pytest.skip("no %s toolchain under ~/.espressif for the native modules" % chip)
    src = str(ROOT / "tests" / "fixtures" / "elf" / "elf_held.moy")
    tmp = tempfile.mkdtemp(prefix="moy_held_")
    out = os.path.join(tmp, "elf_held.moy")
    elf_cart.build(src, out, [chip], signed=key_named())
    wasm_cart.build(src, os.path.join(tmp, "w.moy"), chips=())
    shutil.copy(os.path.join(tmp, "w.moy", "main.wasm"), os.path.join(out, "main.wasm"))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board_dir, out, root + "/elf_held.moy")
    board.pyval(RESCAN, timeout=60)
    if not key_named():
        native_opt(board, "elf_held.moy")
    stats = "__import__('moy_glass').front_stats()"
    live = "__import__('moy_play').front_live()"
    key = "ws.input.source('local').set_button(%r, %r)"

    def press(k):
        assert board.pyexec(key % (k, True)), board.last_error
        board.drain(0.3)
        assert board.pyexec(key % (k, False)), board.last_error

    def shows(what):
        _until(board, live, what + ": the run did not take the front")
        # A notice over the game, the last crash's say, has it copied till it goes.
        _until(board, stats + "[0] > 0", what + ": none of its pictures is shown from its memory", 20)
        a = board.pyval(stats, strict=True)
        n = board.pyval("list(%s)[0]" % PMEM, strict=True)
        board.drain(2.0)
        b = board.pyval(stats, strict=True)
        assert b[2] == 0, (what, "its pictures are copied", b)
        assert b[0] - a[0] >= 20, (what, "few pictures were shown", a, b)
        assert board.pyval("list(%s)[0]" % PMEM, strict=True) - n >= 20, what
        return b[0] - a[0]

    shown = []
    for end in ("b", "a"):
        line = board.cmd("run held frame", wait_for="REMOTE run", timeout=60)
        assert line is not None and "no cart match" not in line, line
        try:
            n = shows("in front")
            board.pyexec("ws.pause.show()")
            _until(board, "ws.pause.open and not " + live, "the pause card never opened")
            got = board.pyval("(lambda p: [min(p), max(p)])(bytes(__import__('moy_evq')"
                              ".screen_pixels(ws.run.player.lua.pid))[:76800])",
                              timeout=30, strict=True)
            assert got[0] == got[1] > 0, ("the picture under the pause menu is not one", got)
            board.pyexec("ws.pause.close()")
            n += shows("after the pause")
            press(end)
            _until(board, "not " + live, "the game did not end on %r" % end)
            said = board.pyval("str(ws.run.player.cart_error or '')", strict=True)
            assert ("SIGSEGV" in said) == (end == "a"), (end, said)
            shown.append(n)
        finally:
            board.leave_cart()
    return tuple(shown)


def elf_lane_cores(board, board_dir):
    """The Lane Core game (native/moy_elf/moy_umode.h, THE LANE THAT
    COMPUTES), unsigned: a lane made anew each round that first computes in
    float on whichever of two busy cores it runs. The core each round's lane was
    pinned to, as moy_elf.info read it."""
    import shutil
    import tempfile
    import time as _t
    from tools import elf_cart, wasm_cart
    chip = _wasm_chip(board_dir)
    if not elf_cart.available(chip):
        pytest.skip("no %s toolchain under ~/.espressif for the native modules" % chip)
    src = str(ROOT / "tests" / "fixtures" / "elf" / "elf_lane_core.moy")
    tmp = tempfile.mkdtemp(prefix="moy_lane_")
    out = os.path.join(tmp, "elf_lane_core.moy")
    elf_cart.build(src, out, [chip], signed=False)
    wasm_cart.build(src, os.path.join(tmp, "w.moy"), chips=())
    shutil.copy(os.path.join(tmp, "w.moy", "main.wasm"), os.path.join(out, "main.wasm"))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board_dir, out, root + "/elf_lane_core.moy")
    board.pyval(RESCAN, timeout=60)
    seen = []

    def _watch(b):
        was = None
        end = _t.monotonic() + 60
        while _t.monotonic() < end:
            got = b.pyval("__import__('moy_elf').info(ws.run.player.pid)", timeout=30, strict=True)
            home, spinner, lane = got[9][:3]
            assert home == 0 and spinner in (-1, None), got
            if lane in (0, 1) and was not in (0, 1):
                seen.append(lane)
            if seen and spinner is None:
                return
            was = lane
            _t.sleep(0.05)
    _runs_clean(board, "Lane Core", check=_watch)
    return seen


def elf_late_writes(board, board_dir):
    """The Late Write game run and left three times: after each
    its file's first byte and whether the rest follows from it, and how many
    threads were killed at an end and processes left running."""
    import shutil
    import tempfile
    from tools import elf_cart, wasm_cart
    chip = _wasm_chip(board_dir)
    if not elf_cart.available(chip):
        pytest.skip("no %s toolchain under ~/.espressif for the native modules" % chip)
    src = str(ROOT / "tests" / "fixtures" / "elf" / "elf_late_write.moy")
    tmp = tempfile.mkdtemp(prefix="moy_late_")
    out = os.path.join(tmp, "elf_late_write.moy")
    elf_cart.build(src, out, [chip], signed=key_named())
    wasm_cart.build(src, os.path.join(tmp, "w.moy"), chips=())
    shutil.copy(os.path.join(tmp, "w.moy", "main.wasm"), os.path.join(out, "main.wasm"))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board_dir, out, root + "/elf_late_write.moy")
    board.pyval(RESCAN, timeout=60)
    if not key_named():
        native_opt(board, "elf_late_write.moy")
    late = root.rsplit("/", 1)[0] + "/apps/elf_late_write/saves%2flate"
    board.pyexec("""def _late(ws=ws):
    try:
        f = open(%r, 'rb')
    except OSError:
        return (0, False)
    with f:
        first, at, ok = None, 0, True
        while ok:
            b = f.read(1792)            # 7 * 256: the bytes come round
            if not b:
                break
            if first is None:
                first, want = b[0], bytes((b[0] + i * 7) & 255 for i in range(1792))
            ok = b == want[:len(b)]
            at += len(b)
    return (first, ok and at == 262144)
ws._late = _late
def _late_gone(ws=ws):
    try:
        __import__('os').remove(%r)
    except OSError:
        pass
ws._late_gone = _late_gone""" % (late, late), strict=True)
    try:
        board.pyval("ws.with_sd(ws._late_gone) or 1", timeout=20, strict=True)
        before = board.pyval("__import__('moy_elf').stats()", strict=True)
        runs = []
        for _ in range(3):
            _runs_clean(board, "Late Write")
            runs.append(tuple(board.pyval("ws.with_sd(ws._late)", timeout=60, strict=True)))
        after = board.pyval("__import__('moy_elf').stats()", strict=True)
        return runs, (after[2] - before[2], after[3] - before[3])
    finally:
        board.pyexec("ws.with_sd(ws._late_gone)\ndel ws._late, ws._late_gone", strict=True)


def elf_runs_in_place(board, board_dir):
    """A P4 runs a signed C module in place (native/moy_elf/README.md, In
    place on the P4s): a driver-like one and a threaded one written into the
    code area at their first run and found there by the runs after, their
    text in flash and only their data in RAM, in U-mode; one that faults
    there ends alone with its own pc; area(False) runs one from its file's
    copy instead; a reboot keeps the extents and the next run starts from
    them, its data fresh. Prints what each way holds."""
    import tempfile
    from tools import elf_cart
    chip = _wasm_chip(board_dir)
    if not elf_cart.available(chip):
        pytest.skip("no %s toolchain under ~/.espressif for the native modules" % chip)
    wasm_signing_key()
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    tmp = tempfile.mkdtemp(prefix="moy_elf_")
    for name in ("elf_xip", "elf_probe", "elf_wild"):
        out = os.path.join(tmp, name + ".moy")
        elf_cart.build(str(ROOT / "tests" / "fixtures" / "elf" / (name + ".moy")), out, [chip])
        _push_folder(board, board_dir, out, root + "/" + name + ".moy")
    board.pyval(RESCAN, timeout=60)
    elf = "__import__('moy_elf')"

    def runs(line, want, where):
        got = _sh(board, line, timeout=120)
        assert got == want, "%s -> %r (%s)" % (line, got, _where(board))
        load = board.pyval(elf + ".load()", strict=True)
        assert load[5] == where, (line, load)
        return load

    board.pyval(elf + ".area(True)", strict=True)
    runs("elf.xip/xip bump 3", (8, ["counter 8 total 6 ring 0 made 42"]), 2)
    area = runs("elf.xip/xip", (0, ["counter 0 total 5 ring 0 made 42"]), 2)
    runs("elf.probe/probe threads", (0, ["count 4000", "joined 6"]), 2)
    st, got = _sh(board, "elf.wild/wild store 0x4ff40000", timeout=60)
    assert st == 139 and "killed" in " ".join(got), (st, got)
    fault = board.pyval(elf + ".faults()[0]", strict=True)
    assert fault[2] == 7 and "wild" in fault[1] and fault[3] < 0x10000, fault
    assert board.pyval(elf + ".load()[5]", strict=True) == 2
    board.pyval(elf + ".area(False)", strict=True)
    try:
        copy = runs("elf.xip/xip", (0, ["counter 0 total 5 ring 0 made 42"]), 1)
    finally:
        board.pyval(elf + ".area(True)", strict=True)
    print("\nELF %s in place holds %d B, from its file %d B; started in %d us, "
          "admitted in %d us" % (chip, area[6], copy[6], area[2], area[1]))
    glass.reboot(board)
    n0 = board.pyval(elf + ".area()[1]", strict=True)
    runs("elf.xip/xip bump 0", (1, ["counter 1 total 10 ring 1 made 42"]), 2)
    assert board.pyval(elf + ".area()[1]", strict=True) == n0 + 1
    stats = board.pyval(elf + ".stats()", strict=True)
    assert stats[3] == 0, stats
    _elf_healthy(board, "the in-place runs")


def elf_runs_in_place_s3(board, board_dir):
    """An S3 runs a big signed C module in place (native/moy_elf/README.md,
    In place on the S3s): the fixture, built past the threshold
    (elf_cart.CHIPS' xip_min at 0), is written into the code area at its
    first run with its text on a flash page and found there by the runs
    after, its literal pool in a PSRAM page the window maps below its text;
    area(False) runs it from its file's copy; a reboot keeps the extent and
    the next run starts from it, its data fresh. Prints what each way holds."""
    import tempfile
    from tools import elf_cart, elf_xip
    chip = _wasm_chip(board_dir)
    if not elf_cart.available(chip):
        pytest.skip("no %s toolchain under ~/.espressif for the native modules" % chip)
    wasm_signing_key()
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    tmp = tempfile.mkdtemp(prefix="moy_elf_")
    out = os.path.join(tmp, "elf_xip.moy")
    least = elf_cart.CHIPS[chip]["xip_min"]
    elf_cart.CHIPS[chip]["xip_min"] = 0
    try:
        mod = elf_cart.build(str(ROOT / "tests" / "fixtures" / "elf" / "elf_xip.moy"), out,
                             [chip])[chip]
    finally:
        elf_cart.CHIPS[chip]["xip_min"] = least
    with open(mod, "rb") as f:
        assert elf_xip.Elf(f.read()).section(".moy.xip") is not None
    _push_folder(board, board_dir, out, root + "/elf_xip.moy")
    board.pyval(RESCAN, timeout=60)
    elf = "__import__('moy_elf')"

    def runs(line, want, where):
        got = _sh(board, line, timeout=120)
        assert got == want, "%s -> %r (%s)" % (line, got, _where(board))
        load = board.pyval(elf + ".load()", strict=True)
        assert load[5] == where, (line, load)
        return load

    board.pyval(elf + ".area(True)", strict=True)
    runs("elf.xip/xip bump 3", (8, ["counter 8 total 6 ring 0 made 42"]), 2)
    area = runs("elf.xip/xip", (0, ["counter 0 total 5 ring 0 made 42"]), 2)
    board.pyval(elf + ".area(False)", strict=True)
    try:
        copy = runs("elf.xip/xip", (0, ["counter 0 total 5 ring 0 made 42"]), 1)
    finally:
        board.pyval(elf + ".area(True)", strict=True)
    print("\nELF %s in place holds %d B, from its file %d B; started in %d us, "
          "admitted in %d us" % (chip, area[6], copy[6], area[2], area[1]))
    glass.reboot(board)
    n0 = board.pyval(elf + ".area()[1]", strict=True)
    runs("elf.xip/xip bump 0", (1, ["counter 1 total 10 ring 1 made 42"]), 2)
    assert board.pyval(elf + ".area()[1]", strict=True) == n0 + 1
    stats = board.pyval(elf + ".stats()", strict=True)
    assert stats[3] == 0, stats
    _elf_healthy(board, "the in-place runs")


def _elf_healthy(board, what, f0=None):
    """After an attack: the heap intact (heap_caps_check_integrity_all), the
    console's task and every native thread with stack to spare, and the
    console's frames still going."""
    ok, vm_free, thr_free = board.pyval("__import__('moy_elf').check()", strict=True)
    assert ok, "the heap is corrupt after " + what
    assert vm_free > 512 and (thr_free is None or thr_free > 256), (what, vm_free, thr_free)
    if f0 is not None:
        assert board.state(keys=("upcall_totals",))["upcall_totals"][0] > f0, "the frame stopped: " + what


def _elf_attacks(board, root, chip, signed):
    """The P4's ELF isolation under attack (native/moy_elf/README.md,
    "Isolation"), each attack followed by _elf_healthy:

    - every pointer argument of every checked row (native/os_calls.json, by
      tools/gen_os_table.py into the fixture's rows.h) handed memory outside
      the process -- NULL, the kernel's, the console's PSRAM, another live
      process's mapping -- or a buffer straddling the end of the process's
      memory: each ends the process alone, SIGSEGV naming the row; every
      nullable one as NULL, and every counted one as a kernel pointer with a
      count of 0, answered;
    - every descriptor, thread, directory, mutex and mapping argument stale,
      foreign, junk or reused after its close: an error, never another's;
    - sp pointed at the kernel's memory, the console's and a sibling
      thread's stack, then a row, an illegal instruction and interrupts;
    - teardown: a process ended (exit, Ctrl-C) with its threads inside rows,
      a thread ending while the process's end runs, slots reused right after
      a reap, a service stopped over and over while its watch job runs.

    The suite runs one outside case and one straddle case per argument and a
    few teardown rounds; MOYBYTE_ELF_SWEEP=all runs every case and
    MOYBYTE_ELF_SOAK=N that many rounds."""
    mod = "%s/elf_wild.moy/main.%s.elf" % (root, chip)
    flags = 0 if signed else 2
    psram = board.pyval("id(ws)", strict=True) & 0xffffffff
    pid = 9461
    seq = board.pyval("__import__('moy_log').next()", strict=True)
    why = board.pyval("__import__('moy_elf').service(%r, %d, 'elf.wild', %d)" % (mod, pid, flags),
                      strict=True)
    assert why is None, why
    hold = None
    t0 = time.monotonic()
    while hold is None and time.monotonic() - t0 < 10:
        for r in board.pyval("[r[4] for r in __import__('moy_log').read(%d, 64) if r[3] == %d]"
                             % (seq, pid), strict=True):
            if r.startswith("hold "):
                hold = [int(v, 16) for v in r.split()[1:4]]
        time.sleep(0.2)
    assert hold is not None, "the holding service never said what it holds"
    f_map, f_thr, f_mtx = hold
    try:
        # the argument sweep
        f0 = board.state(keys=("upcall_totals",))["upcall_totals"][0]
        st, out = _sh(board, "elf.wild/wild cases 0x%x" % f_map, timeout=60)
        cases = [l.split() for l in out if l[:1].isdigit()]
        assert st == 0 and cases, out
        full = os.environ.get("MOYBYTE_ELF_SWEEP") == "all"
        # each argument once outside the process (its kind turning with the
        # row) and once across its memory's end
        pick, seen = [], {}
        for c, row, name, arg, bad in cases:
            n = seen.get((row, arg), 0)
            outside = bad in ("null", "kernel", "psram", "foreign")
            if full or bad == "mapend" or (outside and n == (int(row) + int(arg)) % 3):
                pick.append((c, name))
            seen[(row, arg)] = n + outside
        names = dict(pick)
        t1 = time.monotonic()
        for k in range(0, len(pick), 40):
            ids = " ".join(c for c, _n in pick[k:k + 40])
            st, out = _sh(board, "for c in %s; do elf.wild/wild sweep $c 0x%x 0x%x; "
                          "echo \"case $c $?\"; done" % (ids, psram, f_map), timeout=600)
            said = []
            for l in out:
                if l.startswith("case "):
                    _w, c, code = l.split()
                    text = " ".join(said)
                    assert code == "139" and "passed a row memory outside it (%s)" % names[c] \
                        in text and "survived" not in text, (c, names[c], code, said)
                    said = []
                else:
                    said.append(l)
        sweep_s = time.monotonic() - t1
        _elf_healthy(board, "the argument sweep", f0)
        for mode, want in (("nulls", "nulls "), ("zeros", "zeros ")):
            st, out = _sh(board, "elf.wild/wild " + mode, timeout=120)
            assert st == 0 and any(l.startswith(want) and l.endswith(" ok") for l in out), \
                (mode, st, out)
        _elf_healthy(board, "the NULL and empty arguments")

        # handles
        st, out = _sh(board, "cd; mkdir -p Documents; cd Documents; elf.wild/wild handles "
                      "0x%x 0x%x 0x%x" % (f_thr, f_mtx, f_map), timeout=180)
        assert (st, out[-1:]) == (0, ["handles ok"]), out
        st, out = _sh(board, "elf.wild/wild unmapped", timeout=60)
        assert st == 139 and "read outside its memory" in " ".join(out), (st, out)
        st, out = _sh(board, "elf.wild/wild load 0x%x" % f_map, timeout=60)
        assert st == 139 and "read outside its memory" in " ".join(out), (st, out)
        _elf_healthy(board, "the handle sweep")

        # stack pivots
        for target in (0x4ff40000, psram):
            for act, status, said in (("ecall", 139, "pivot ecall ok"), ("ill", 132, "illegal"),
                                      ("spin", 139, "wrote outside")):
                f0 = board.state(keys=("upcall_totals",))["upcall_totals"][0]
                st, out = _sh(board, "elf.wild/wild pivot 0x%x %s" % (target, act), timeout=60)
                assert st == status and said in " ".join(out), (target, act, st, out)
                _elf_healthy(board, "a pivot (%s) onto 0x%x" % (act, target), f0)
        st, out = _sh(board, "elf.wild/wild pivot 0 sib", timeout=60)
        assert (st, out) == (0, ["spun"]), out

        # teardown
        rounds = int(os.environ.get("MOYBYTE_ELF_SOAK", "4"))
        f0 = board.state(keys=("upcall_totals",))["upcall_totals"][0]
        st, out = _sh(board, "i=0; while [ $i -lt %d ]; do elf.wild/wild churn 40; "
                      "echo \"churn $?\"; i=$((i+1)); done" % (rounds * 5), timeout=60 + 10 * rounds)
        assert st == 0 and [l for l in out if l.startswith("churn")] == ["churn 3"] * rounds * 5, out
        for _ in range(rounds):
            n0 = len(board.lines)
            board._write_line("sh elf.wild/wild churn 0")
            assert board.wait_line("SH churning", 30) is not None, board.lines[n0:]
            time.sleep(0.3)
            board._write_line("sh ^C")
            assert _said_since(board, n0, "SH end 130", 30), board.lines[n0:]
        _elf_healthy(board, "the churn", f0)
    finally:
        code = board.pyval("__import__('moy_elf').stop(%d)" % pid, strict=True)
    assert code == 0, code
    for i in range(rounds * 2):
        why = board.pyval("__import__('moy_elf').service(%r, %d, 'elf.wild', %d)"
                          % (mod, pid + 1 + i, flags), strict=True)
        assert why is None, why
        time.sleep(0.05 * (i % 4))
        code = board.pyval("__import__('moy_elf').stop(%d)" % (pid + 1 + i), strict=True)
        assert code in (0, 137), code
    _elf_healthy(board, "the services stopped while watched")
    print("\nELF attacks: %d sweep cases in %.1f s, %d teardown rounds"
          % (len(pick), sweep_s, rounds))


def _elf_nc_both_ways(board):
    """The SDK's netcat on the board against a socket on this machine: it
    dials one listening here, then listens for this machine to dial it. The
    board joins its kept network for the socket's "native" hold; a board
    whose network does not reach this machine skips."""
    import socket
    import threading
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))         # no packet: the route's own address
        here = probe.getsockname()[0]
    finally:
        probe.close()
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", 0))
    srv.listen(1)
    srv.settimeout(60)
    port = srv.getsockname()[1]
    heard = []
    peer = []

    def serve():
        try:
            conn, addr = srv.accept()
        except OSError:
            return
        peer.append(addr[0])
        with conn:
            data = b""
            while True:
                b = conn.recv(256)
                if not b:
                    break
                data += b
            heard.append(data)
            conn.sendall(b"world\n")

    th = threading.Thread(target=serve, daemon=True)
    th.start()
    st, got = _sh(board, "echo hello | elf.nc/nc %s %d" % (here, port), timeout=90)
    srv.close()
    th.join(5)
    if not heard:
        pytest.skip("the board's network does not reach %s (%s: %r)" % (here, st, got))
    assert heard == [b"hello\n"] and (st, got) == (0, ["world"]), (heard, st, got)
    ip = peer[0]                # the radio's hold ended with nc: status() may read None
    lport = 7000 + os.getpid() % 1000
    answered = []

    def dial():
        t0 = time.monotonic()
        while time.monotonic() - t0 < 60:
            try:
                conn = socket.create_connection((ip, lport), timeout=5)
            except OSError:
                time.sleep(0.5)
                continue
            with conn:
                conn.sendall(b"pong\n")
                data = b""
                while True:
                    b = conn.recv(256)
                    if not b:
                        break
                    data += b
                answered.append(data)
            return

    th = threading.Thread(target=dial, daemon=True)
    th.start()
    st, got = _sh(board, "echo ping | elf.nc/nc -l -p %d" % lport, timeout=90)
    th.join(10)
    assert answered == [b"ping\n"] and (st, got) == (0, ["pong"]), (answered, st, got)
    held = board.state().get("wifi_held", [])
    assert not [h for h in held if h.split(":")[0] == "native"], held


def wasm_app_reaches_its_roles(board, root):
    """App Roles Wasm runs with its prefs and theme imports and no crossing of
    any class but the console's frame, each prefs row answered in C on the
    run's own task, none hopped to the VM's (moy_app.wasm_hops: rows of how
    "here" and hops, counted); the module one permission short is refused
    at load naming prefs_get; App Shell Wasm's verdict keeps the VM, naming its
    shell-served import. Leaves the desk as it found it."""
    hops0 = board.pyval("__import__('moy_app').wasm_hops()", strict=True)
    svc0, others = service_counts(board), Background(board)
    line = board.cmd("run %s" % APP_ROLES[1].lower(), wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    try:
        st = cart_up(board)
        assert st.get("cart") == APP_ROLES[1], st.get("cart")
        assert not st.get("cart_error"), st["cart_error"]
        assert not st.get("notice"), st["notice"]
        # The run's books hold no crossing but the console's own frame.
        play = st.get("play")
        assert play is not None and run_crossings(play, others) == [0, 0, 0, 0, 0], \
            (play, services_since(board, svc0))
    finally:
        board.leave_cart()
    # The run's frames were the kernel's: its end healed the crash guard.
    strikes = board.pyval("ws.app_guard.strikes(ws.spine.app_cart_id(next(c for c in ws.carts.all "
                          "if c['title'] == %r)))" % APP_ROLES[1], strict=True)
    assert strikes == 0, "the run's end left %r strikes" % strikes
    hops1 = board.pyval("__import__('moy_app').wasm_hops()", strict=True)
    n, _us, _work, here = [b - a for a, b in zip(hops0, hops1)]
    assert here >= 2, "prefs.get and prefs.set were not answered here: %r -> %r" % (
        hops0, hops1)
    assert n == 0, "the run hopped to the VM: %r -> %r" % (hops0, hops1)
    print("\nWASM APP: %d rows answered here, %d hops" % (here, n))
    line = board.cmd("run %s" % APP_SHORT[1].lower(), wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    try:
        err = cart_up(board).get("cart_error") or ""
        assert "moybyte.app.prefs_get" in err, err
    finally:
        board.leave_cart()
    census = board.pyval("__import__('moy_play').census(%r)"
                         % (root + "/wasm_app_shell.moy"), strict=True)
    assert list(census) == ["wasm", False, "import moybyte.app.theme_set_variant"], census
    census = board.pyval("__import__('moy_play').census(%r)"
                         % (root + "/wasm_app_roles.moy"), strict=True)
    assert list(census) == ["wasm", True, "free"], census

# What a board's tier is to its page: the system canvas's w and h, whether the
# desk is the windowed WM's, the system font scale and the glass's diagonal
# (`panel_diagonal_in`, board.toml's [panel], which sizes the desk's chrome and
# so the work area a windowed app's canvas spans).
_TIER = ("(ws.sys_canvas.w, ws.sys_canvas.h, type(ws.wm).__name__ == 'WindowedWM', "
         "ws.sys_canvas.font_scale, ws.panel_diagonal_in)")


SVC_BITS = ("web", "-", "update", "healthy", "diag", "sched", "tasks")   # moy_loop.h's MOY_SVC_*


def service_counts(board):
    """The service upcalls by the MOY_SVC_* bit they carried, in total."""
    return board.pyval("__import__('moy_loop').service_counts()", strict=True)


def services_since(board, n0):
    """The services that crossed since `n0` (service_counts), by name: what
    a run's MOY_UPC_SERVICE count was."""
    n1 = service_counts(board)
    return dict((SVC_BITS[i], b - a) for i, (a, b) in enumerate(zip(n0, n1)) if b != a)


def run_crossings(play, others):
    """A run's crossings past the console's frame (its books' upcalls[1:]),
    less the SERVICE crossings the background apps made since `others`
    (on_glass.Background) was taken: an app on a task of its own crosses on
    the loop's frame whatever runs in front."""
    ups = list(play["upcalls"][1:])
    ups[2] = max(0, ups[2] - sum(others.wanted().values()))
    return ups


def wasm_app_draws_the_toolkit(board, root):
    """App Tree Wasm's UI tree page is drawn by the engine in the toolkit's
    widgets (sdk/include/moybyte/uitree.h): no row fails, the page's pixels
    are the host's run's, the run crosses into Python for nothing but the
    console's frame and the census keeps it VM-free. Leaves the desk and the
    look as it found them: the page runs under `known_look`, since the host's
    side is a seeded theme's and a saved `custom` is the board's own."""
    with known_look(board):
        _wasm_app_draws_the_toolkit(board, root)


def _wasm_app_draws_the_toolkit(board, root):
    _pm, host = app_tree_host_page(board.pyval(
        "(ws.look.theme_name, ws.look.theme_variant, __import__('moy_ui').input())",
        strict=True), board.pyval(_TIER, strict=True))
    pm_expr = ("(lambda a: (__import__('moycore').pmem_image(a), list(a))[1])"
               "(__import__('array').array('i', bytearray(1024)))")
    svc0, others = service_counts(board), Background(board)
    line = board.cmd("run %s" % APP_TREE[1].lower(), wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    try:
        st = cart_up(board)
        assert st.get("cart") == APP_TREE[1], st.get("cart")
        assert not st.get("cart_error"), st["cart_error"]
        play = st.get("play")
        assert play is not None and run_crossings(play, others) == [0, 0, 0, 0, 0], \
            (play, services_since(board, svc0))
        pm = board.pyval(pm_expr, timeout=30, strict=True)
        assert pm[_UI_FAIL] == 0, "a uitree row answered -%d" % pm[_UI_FAIL]
        assert pm[_UI_FRAMES] > 0, pm
        got = board.pyval(_RUN_CRC, timeout=30, strict=True)
        assert got == host, "the page's crc %r, the host's %r" % (got, host)
        assert not board.state(keys=("cart_error",)).get("cart_error")
    finally:
        board.leave_cart()
    census = board.pyval("__import__('moy_play').census(%r)" % (root + "/wasm_app_tree.moy"),
                         strict=True)
    assert list(census) == ["wasm", True, "free"], census


def wasm_cart_fps(board, title, seconds=10.0, check=None):
    """Run `title` from the launcher, check it ticks with no error on the
    wasm runtime, and read its drawn fps off the PERF line over `seconds`
    (the first sample is the start and is dropped), under PERF DIAG.
    `check(board)` runs once the cart is up. Leaves the desk and the diag as
    it found them. Returns (median drawn fps, [every sample's (drawn,
    looped)])."""
    with perf_diag(board):
        return _wasm_cart_fps(board, title, seconds, check)


def _wasm_cart_fps(board, title, seconds, check):
    from runtime.perf_line import parse_perf
    assert board.state().get("wifi_held") == rest_holders(board), \
        "WiFi is held: not a cart's state"
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    try:
        st = cart_up(board)
        assert st.get("cart") == title, st.get("cart")
        assert not st.get("cart_error"), st["cart_error"]
        assert not st.get("notice"), st["notice"]
        if check is not None:
            check(board)
        n0 = len(board.lines)
        board.drain(seconds)
        st = board.state()
        assert not st.get("cart_error"), st["cart_error"]
        slug = title.replace(" ", "_")
        got = [parse_perf(ln) for ln in board.perf_lines(n0)]
        samples = [g["fps"] for g in got if g.get("cart") == slug]
    finally:
        board.leave_cart()
    assert len(samples) >= 3, "too few PERF samples under %s: %r" % (title, got)
    drawn = sorted(s[0] for s in samples[1:])
    median = drawn[len(drawn) // 2]
    print("\nWASM %s: drawn fps %s (median %s)" % (
        title, [s[0] for s in samples], median))
    return median, samples


def hello_read_its_greeting(board):
    """The hello cart's `read` crossed to the VM and back: its greeting's
    black band spans the text (8 pixels a character) only when the read
    returned the file's bytes; with nothing read it is 8 pixels wide and row 9
    at x=24 is the blit's gradient. The system notice an interpreted run
    shows ("Running slowly"), which the kernel's front draws centred over the
    top of the run's canvas, spans the band, so it is said again for no time
    and the band read from a frame drawn after it is down. The band is read
    through the VM, so a run the kernel took with the VM stopped fails here
    with its verdict (`state`'s `run`)."""
    run = board.state().get("run") or {}
    assert not run.get("vm_down"), "Hello Wasm ran with the VM stopped: %r" % (run,)
    if board.pyval("ws.notice_up is not None", strict=True):
        board.pyval("ws.notices.notice(*ws.notice_up, ms=0)", strict=True)
        board.drain(0.5)
    px = board.pyval("(lambda b, i: b[i] | b[i + 1] << 8)"
                     "(ws.run.canvas._buf, 2 * (9 * ws.run.canvas.w + 24))", strict=True)
    black = board.pyval("ws.run.canvas._wire[0]", strict=True)
    assert px == black, "the greeting was not read: pixel %#06x" % px


def wasm_cart_holds_its_floor(board, title, floor, check=None):
    """The compiled cart presents at or above this board's pinned floor."""
    fps, _samples = wasm_cart_fps(board, title, check=check)
    assert fps >= floor, "%s drew %s fps, under the floor %s" % (title, fps, floor)
    return fps


def jet_fps(board, seconds=10.0):
    """The showcase run uncapped from the launcher with `diag 1`: (median
    drawn fps, median render ms -- the cart's _draw, Jet's render and the
    blit565 and HUD over it). Leaves uncap and diag as it found them."""
    from runtime.perf_line import parse_perf
    # `state`'s uncap is the running cart's; the switch the next run takes is
    # `ws.uncap`, which is what `uncap` sets.
    uncap_was = bool(board.pyval("getattr(ws, 'uncap', False)", timeout=10))
    with perf_diag(board):
        board.cmd("uncap 1", wait_for="REMOTE uncap")
        n0 = len(board.lines)
        try:
            fps, _samples = wasm_cart_fps(board, JET_TITLE, seconds)
        finally:
            board.cmd("uncap %d" % uncap_was, wait_for="REMOTE uncap")
    slug = JET_TITLE.replace(" ", "_")
    render = sorted(g["render"] for g in map(parse_perf, board.perf_lines(n0))
                    if g.get("cart") == slug and g.get("render") is not None)
    ms = render[len(render) // 2] if render else None
    print("JET %s: drawn fps %s, render %s ms" % (board.expect_board, fps, ms))
    return fps, ms


def jet_holds_its_floor(board, board_dir, floor, seconds=10.0, **config):
    """The showcase in the mode `config` names presents at or above this
    board's pinned floor, uncapped, its median over `seconds`. The cart
    stays installed, with the config.json it ships with."""
    jet_push(board, board_dir, **config)
    try:
        fps, _ms = jet_fps(board, seconds)
    finally:
        jet_push(board, board_dir)
    assert fps >= floor, "%s (%s) drew %s fps uncapped, under the floor %s" % (
        JET_TITLE, config or "as shipped", fps, floor)
    return fps


def _wasm_fixture_variant(board, board_dir, chip, title, slug, change=None,
                          signed=None, chips=None):
    """The hello cart built for `chip` under another title, its module
    signed as `signed` says or as `wasm_build` does (None), `change(folder)` applied, pushed as
    `wasm_<slug>.moy` and rescanned. `chips`, when given, overrides which
    chips get a module at all -- `()` builds a cart with none, main.wasm
    only."""
    import tempfile
    from tools import wasm_cart
    tmp = tempfile.mkdtemp(prefix="moy_wasm_%s_" % slug)
    out = os.path.join(tmp, slug + ".moy")
    src = ROOT / "tests" / "fixtures" / "wasm" / "hello.moy"
    chips = (chip,) if chips is None else chips
    if signed is None:
        wasm_build(src, out, chips=chips)
    else:
        wasm_cart.build(str(src), out, chips=chips, signed=signed)
    with open(os.path.join(out, "manifest.json")) as f:
        man = f.read().replace('"Hello Wasm"', '"%s"' % title)
    with open(os.path.join(out, "manifest.json"), "w") as f:
        f.write(man)
    if change is not None:
        change(out)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    _push_one_shot(board, board_dir, out, root.rstrip("/") + "/wasm_" + slug + ".moy")
    board.pyval(RESCAN, timeout=60)


def _wasm_run_error(board, title):
    """Run `title` from the launcher and return the Player's cart_error."""
    board.cmd("run %s" % title.lower(), wait_for="REMOTE run")
    try:
        return cart_up(board).get("cart_error") or ""
    finally:
        board.leave_cart()


def wasm_read_of_a_folder_reads_nothing(board, board_dir):
    """`read` of a name that is a folder in the cart reads as a missing file on
    the board's VFS route (moycore's read, through the store's gate): the
    Read Dir fixture writes the size query and a 16-byte read of its own src/
    folder, and the size query of its manifest, into pmem at _init."""
    import tempfile
    chip = _wasm_chip(board_dir)
    tmp = tempfile.mkdtemp(prefix="moy_wasm_readdir_")
    out = os.path.join(tmp, "readdir.moy")
    wasm_build(ROOT / "tests" / "fixtures" / "wasm" / "readdir.moy", out, chips=(chip,))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    _push_one_shot(board, board_dir, out, root.rstrip("/") + "/wasm_readdir.moy")
    board.pyval(RESCAN, timeout=60)
    size = os.path.getsize(os.path.join(out, "manifest.json"))
    pm = ("(lambda a: (__import__('moycore').pmem_image(a), list(a)[:3])[1])"
          "(__import__('array').array('i', bytearray(1024)))")
    got = []

    def _probe(b):
        got.append(b.pyval(pm, timeout=30, strict=True))
    _runs_clean(board, "Read Dir Wasm", check=_probe)
    assert got == [[0, 0, size]], got
    return got[0]


FILES_TITLE = "Files Wasm"
FILES_FOLDER = "wasm_files.moy"
_PMEM4 = ("(lambda a: (__import__('moycore').pmem_image(a), list(a)[:4])[1])"
          "(__import__('array').array('i', bytearray(1024)))")


def wasm_files_push(board, board_dir, fresh=True):
    """The Files Wasm fixture (tests/fixtures/wasm/wasm_files.moy, a compiled
    cart's writable files, moy-spec SPEC.md 16.12) built for this board's chip
    and pushed into the store; with `fresh`, the files it wrote before go, so
    its next run is a first turn."""
    import tempfile
    chip = _wasm_chip(board_dir)
    tmp = tempfile.mkdtemp(prefix="moy_wasm_files_")
    out = os.path.join(tmp, FILES_FOLDER)
    wasm_build(ROOT / "tests" / "fixtures" / "wasm" / FILES_FOLDER, out, chips=(chip,))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    _push_folder(board, board_dir, out, root.rstrip("/") + "/" + FILES_FOLDER)
    if fresh:
        board.pyval("ws.with_sd(lambda: __import__('moy_store_base')._rmtree("
                    "__import__('cart_files').folder_of(str(ws.carts_root) + '/' + %r))) or 1"
                    % FILES_FOLDER, timeout=30, strict=True)
    board.pyval(RESCAN, timeout=60)


def wasm_files_turn(board):
    """Run Files Wasm once and answer its report: [turn, failed checks, the
    failed checks' bits, paths listed under "saves/"]."""
    got = []

    def _probe(b):
        got.append(b.pyval(_PMEM4, timeout=30, strict=True))
    _runs_clean(board, FILES_TITLE, check=_probe)
    return got[0]


def wasm_written_files_outlive_the_session(board, board_dir):
    """A compiled cart's written files on the board's store, through moycore
    and runtime/carts/cart_files.py under the store's gate: the first run writes
    (over a shipped default, "Case" beside "case" -- which the T-Deck's FAT
    card must keep apart), the second run, a new session, finds every file
    and erases them. The reboot between the two is the on-glass pass's
    (`tools/board.py <board> reboot`); a suite keeps its one reset."""
    wasm_files_push(board, board_dir)
    first = wasm_files_turn(board)
    second = wasm_files_turn(board)
    assert (first, second) == ([1, 0, 0, 4], [2, 0, 0, 4]), (first, second)


TAMPERED_TITLE = "Tampered Wasm"


def _tampered_cart(board, board_dir, chip):
    def _tamper(folder):
        from tools import wasm_cart
        wasm_tamper(os.path.join(folder, wasm_cart.aot_name("main.wasm", chip)))

    _wasm_fixture_variant(board, board_dir, chip, TAMPERED_TITLE, "tampered",
                          _tamper, signed=True)


def wasm_tampered_module_is_refused(board, board_dir):
    """A compiled cart whose module was changed after it was signed -- one byte
    of its provenance key -- is refused on the Player's panel before anything
    in it loads, and the desk comes back."""
    wasm_signing_key()
    _tampered_cart(board, board_dir, _wasm_chip(board_dir))
    err = _wasm_run_error(board, TAMPERED_TITLE)
    assert "refused: bad signature" in err, err
    return err


# -- an unsigned module's admission (moy_ota_admit_module) -------------------
#
# A compiled cart whose module carries no signature runs natively only when
# its consent grants "full_access" (app_perms.admits_unsigned; a cart pushed by
# hand has no consent record, so its manifest decides); without it the module
# is refused -- same as no module at all -- and the cart plays on the
# interpreter with the short notice (2026-09-30, "A cart survives its
# firmware").

UNSIGNED_TITLE = "Unsigned Wasm"
UNSIGNED_NATIVE_TITLE = "Unsigned Native Wasm"


def wasm_unsigned_cart_follows_its_consent(board, board_dir):
    """The hello cart with its module built unsigned: a cart that does not
    ask for "full_access" has the module REFUSED, same as an absent one, and plays
    on the interpreter with the short "isn't signed" notice; the same module
    in a cart that asks for "full_access" runs natively and reads its greeting,
    with no notice. A cart whose module was tampered with after signing is
    refused either way -- that is tamper evidence, not staleness -- which a
    run that named no key leaves out."""
    chip = _wasm_chip(board_dir)
    _wasm_fixture_variant(board, board_dir, chip, UNSIGNED_TITLE, "unsigned",
                          signed=False)
    _wasm_fixture_variant(board, board_dir, chip, UNSIGNED_NATIVE_TITLE,
                          "unsigned_native", change=asks_full_access, signed=False)
    tampered = key_named()
    if tampered:
        _tampered_cart(board, board_dir, chip)
    notice = _runs_on_interpreter(board, UNSIGNED_TITLE, cause="unsigned",
                                  check=hello_read_its_greeting)

    def _native_and_greets(b):
        hello_read_its_greeting(b)
        assert b.pyval("bool(ws.run.player.lua.interp)", strict=True) is False
    _runs_clean(board, UNSIGNED_NATIVE_TITLE, check=_native_and_greets)
    if tampered:
        err = _wasm_run_error(board, TAMPERED_TITLE)
        assert "refused: bad signature" in err, err
    print("\nWASM unsigned cart: %r notice without \"native\", native with it"
          % (notice,))
    return notice


# -- a native module Moybyte signed (native/moy_elf/README.md, Signing) ------
#
# tests/fixtures/wasm/dual.moy, one C source as a wasm and a native module:
# the native one runs by default where it is signed (app_perms.native_on),
# whatever the board confines, and the switch off wins.

_DUAL = "next(c for c in ws.carts.all if c.get('title') == 'Dual C')"
_P = "__import__('app_perms')"


def signed_native_runs_by_default(board, board_dir):
    """The dual cart, its native module signed: the native run with no word
    from the user, the wasm one with the switch off. Changed under its
    signature it is refused by name; unsigned, a board that does not confine
    it runs the wasm one until the user says so. Prints what the decision's
    first read of the folder takes, and one after it."""
    import tempfile
    from tools import elf_cart, wasm_cart
    wasm_signing_key()
    chip = _wasm_chip(board_dir)
    if board.pyval("%s._HERE['chip']" % _P, strict=True) != chip:
        pytest.skip("no native tier on this board")
    confines = chip in board.pyval("%s.CONFINING" % _P, strict=True)
    src = str(ROOT / "tests" / "fixtures" / "wasm" / "dual.moy")
    tmp = tempfile.mkdtemp(prefix="moy_dual_")
    dest = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/") + "/dual.moy"
    aid = "%s.app_id(%s)" % (_P, _DUAL)
    module = "main.%s.elf" % chip

    def push(name, signed=True, change=None):
        out = os.path.join(tmp, name, "dual.moy")
        wasm_cart.build(src, out, chips=())
        elf_cart.build(out, out, [chip], signed=signed)
        if change is not None:
            change(os.path.join(out, module))
        _push_one_shot(board, board_dir, out, dest)
        board.pyval(RESCAN, timeout=60)

    def runs(kind):
        def tier(b):
            assert b.pyval("type(ws.run.player.lua).__name__", strict=True) == kind
        _runs_clean(board, "Dual C", check=tier)

    def flip(path):
        with open(path, "r+b") as f:
            f.seek(0x200)
            b = f.read(1)
            f.seek(0x200)
            f.write(bytes([b[0] ^ 1]))

    try:
        push("signed")
        board.pyexec("%s.forget_signed()" % _P, strict=True)
        board.pyexec("def _signed_us(c):\n    import time, app_perms\n    t = time.ticks_us()\n"
                     "    app_perms.signed_native(c)\n"
                     "    return time.ticks_diff(time.ticks_us(), t)\n", strict=True)
        cost = [board.pyval("ws._g['_signed_us'](%s)" % _DUAL, strict=True) for _ in range(2)]
        assert board.pyval("%s.signed_native(%s)" % (_P, _DUAL), strict=True) is True
        runs("ElfGame")
        board.pyexec("ws.consent.turn(%s, 'full_access', False)" % aid, strict=True)
        board.cmd("run dual c", wait_for="REMOTE run")
        try:
            cart_up(board)
            assert board.pyval("type(ws.run.player.lua).__name__", strict=True) == "WasmRun"
        finally:
            board.leave_cart()
        board.pyexec("ws.consent.turn(%s, 'full_access', True)" % aid, strict=True)
        push("changed", change=flip)
        err = _wasm_run_error(board, "Dual C")
        assert "bad signature" in err, err
        push("unsigned", signed=False)
        assert board.pyval("%s.signed_native(%s)" % (_P, _DUAL), strict=True) is False
        board.cmd("run dual c", wait_for="REMOTE run")
        try:
            cart_up(board)
            assert board.pyval("type(ws.run.player.lua).__name__", strict=True) == (
                "ElfGame" if confines else "WasmRun")
        finally:
            board.leave_cart()
    finally:
        board.pyexec("ws.consent.forget(%s)" % aid)
    print("\nSIGNED native: read %d us, kept %d us" % tuple(cost))


_PROCS = "[p for p in range(2, 1024) if __import__('moy_elf').info(p)]"


_SND = "__import__('moy_audio')."


def native_game_ends_with_a_soft_reset(board, board_dir):
    """A soft reset of the VM (`kstop 1`) with no game, then with the dual
    cart's native module open: the game's process is gone with its record
    and its memory (left behind, it polled its closed queue without rest on a
    core of its own). Its memory is read at the next reset, where the
    console state any open cart leaves is given back, after each of three
    games: what the first leaves until the next (the touch pad's faces, 85 KB
    on a 320x480 glass) is not a loss, what every one leaves is. The game then
    opens and ends as before, the fourth in a row, with a sound stream of its
    own. Prints every reading, with the bytes the ledger could still drop."""
    import tempfile
    from tools import elf_cart, wasm_cart
    chip = _wasm_chip(board_dir)
    src = str(ROOT / "tests" / "fixtures" / "wasm" / "dual.moy")
    out = os.path.join(tempfile.mkdtemp(prefix="moy_dual_"), "dual.moy")
    wasm_cart.build(src, out, chips=())
    elf_cart.build(out, out, [chip], signed=key_named())
    dest = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/") + "/dual.moy"
    _push_folder(board, board_dir, out, dest)
    board.pyval(RESCAN, timeout=60)
    if not key_named():
        native_opt(board, "dual.moy")
    # `kstop` saves nothing first: the consent the rescan made would go with a
    # reset inside its write-behind, and the launch then waits on its question.
    assert board.pyval("ws.prefs.write_now()", timeout=20, strict=True)

    def reset():
        """PSRAM's free bytes with the VM down."""
        at = len(board.lines)
        board.cmd("kstop 1", wait_for="REMOTE kstop")
        free, end = None, time.time() + 60
        while free is None and time.time() < end:
            line, at = _line_since(board, at, "KSTOP ", max(0.1, end - time.time()))
            if line is not None and " after " in line:
                free = int(line.split("psram=", 1)[1].split("/")[0])
        assert free is not None, "the soft reset never came back"
        end = time.time() + 120
        while True:
            try:
                if board.state(keys=("stack",))["stack"]:
                    return free
            except RuntimeError:
                pass
            assert time.time() < end, "no console after the soft reset"

    def opened():
        said = board.cmd("run dual c", wait_for="REMOTE run", timeout=30)
        # cart_up alone answers the same for a run refused (the Player's
        # notice), one that failed and one still starting after 2.5 s.
        end = time.time() + 20
        while True:
            pid = board.pyval("getattr(ws.run.player.lua, 'pid', None)", strict=True)
            if pid is not None:
                break
            st = board.state(keys=("stack", "cart", "notice", "cart_error"))
            asked = board.pyval("ws.confirm.open", strict=True)     # its first launch's question
            assert (time.time() < end and not st.get("notice") and not st.get("cart_error")
                    and not asked), (said, st, "asked first" if asked else "")
            time.sleep(0.2)
        st = cart_up(board, "Dual C")
        assert board.pyval("type(ws.run.player.lua).__name__", strict=True) == "ElfGame", st
        if not glass.has("speaker"):
            return pid
        # its own stream, the one open, and the speaker plays from it: the
        # games before it, each cut off by a reset, left none
        s = board.pyval("(ws.run.player.lua._snd or (0, 0))[1]", strict=True)
        assert s > 0 and board.pyval(_SND + "snd_counts(0)[4]", strict=True) == 1, s
        out = board.pyval(_SND + "snd_counts(%d)[1]" % s, strict=True)
        assert board.pyval(_SND + "snd(%d, bytes(512))" % s, strict=True) > 0
        time.sleep(0.3)
        assert board.pyval(_SND + "snd_counts(%d)[1]" % s, strict=True) > out
        return pid

    def spare():
        return board.pyval("__import__('moy_mem').stats()[21]", strict=True)

    before = board.pyval(_PROCS, timeout=20, strict=True)
    reset()                                 # what the session before it held
    reads = [(reset(), spare())]
    left = []
    for _ in range(3):
        opened()
        reset()
        left += board.pyval(_PROCS, timeout=20, strict=True)
        reads.append((reset(), spare()))
    print("\nSOFT RESET: (PSRAM free with the VM down, droppable) with no game, then after each"
          " of three: %r; the compiled processes before %r, after %r" % (reads, before, left))
    pid = opened()
    ran = board.pyval("__import__('moy_elf').info(%d)" % pid)
    board.leave_cart()
    assert ran is not None
    assert board.pyval("__import__('moy_elf').info(%d)" % pid) is None
    assert left == [p for p in left if p in before], (before, left)
    assert reads[1][0] - reads[3][0] < 65536, reads


def native_service_starts_and_stops(board, board_dir):
    """A native service on the scheduler: running on its task with its
    queue, waiting (its own 20 ms tick wakes it and nothing else), stopped with exit 0 and its
    record gone; and one whose queue closes under it ends by itself."""
    import tempfile
    from tools import elf_cart
    chip = _wasm_chip(board_dir)
    out = os.path.join(tempfile.mkdtemp(prefix="moy_svc_"), "elf_svc.moy")
    elf_cart.build(str(ROOT / "tests" / "fixtures" / "elf" / "elf_svc.moy"), out, [chip],
                   signed=key_named())
    dest = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board_dir, out, dest + "/elf_svc.moy")
    board.pyval(RESCAN, timeout=60)
    info = "__import__('moy_elf').info(ws._np)"
    row = "(lambda p: (p.state, p.code))(__import__('scheduler').SCHED.procs[ws._np])"

    def start():
        board.pyexec("import scheduler as S\n"
                     "ws._np = S.start_cart(ws, next(c for c in ws.carts.all"
                     " if c.get('id') == 'elf.svc'))", strict=True)
        assert board.pyval("ws._np", strict=True) is not None
        time.sleep(1)
        a = board.pyval(info, strict=True)
        time.sleep(2)
        b = board.pyval(info, strict=True)
        assert b[2] - a[2] < 400, "a service on a 20 ms tick woke %d times in 2 s" % (b[2] - a[2])

    try:
        start()
        assert board.pyval("__import__('scheduler').SCHED.stop(ws._np)", timeout=20, strict=True)
        assert board.pyval(row, strict=True)[1] == 0
        assert board.pyval(info) is None
        start()
        board.pyval("__import__('moy_evq').close(ws._np)", strict=True)
        end = time.time() + 10
        while board.pyval(info) is not None:
            assert time.time() < end, "its queue is closed and it runs on"
            time.sleep(0.5)
    finally:
        board.pyexec("import scheduler as S\nS.SCHED.stop(ws._np)")
        board.pyexec("ws.consent.forget('elf.svc')")


# -- a cart too big for the board (native/moy_wasm/README.md) --------------
#
# A compiled cart above what a board can fit is allowed, and the board refuses
# it at launch with a plain notice -- never an error panel, never a crash. The
# Player compares the cart's load footprint, by the engine's own sizing, with
# what the board can give it before anything loads (`moy_wasm.fit`, in C).

HUGE_TITLE = "Huge Wasm"


def wasm_fit(board, title):
    """((total, block), (free, largest)) the Player's fit check reads for
    the cart `title`: its footprint and the free PSRAM its load can count
    on."""
    fit = board.pyval(
        "(lambda c, r: r.fit(c))"
        "([c for c in ws.carts.all if c['title'] == %r][0], ws.runtimes['wasm'])"
        % title, timeout=30, strict=True)
    return tuple(fit[:2]), tuple(fit[2:])


def _notice_on_launch(board, title, text=None):
    """Run `title` from the launcher and return the notice it opened -- the
    fit notice, or exactly `text` -- asserting it is a notice and not an
    error, and that nothing loaded."""
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
    assert line is not None and "no cart match" not in line, line
    try:
        st = cart_up(board)
        assert st.get("cart") == title, st.get("cart")
        assert not st.get("cart_error"), st["cart_error"]
        notice = st.get("notice") or ""
        if text is not None:
            assert notice == text, notice
        else:
            assert notice.startswith(title + " needs ") and " MB " in notice, notice
        assert board.pyval("ws.run.player.lua is None", strict=True) is True
        return notice
    finally:
        board.leave_cart()


def a_stuck_run_is_ended(board, runtime):
    """`runtime`'s stuck fixture, run from the launcher: within the budget
    and a poll its frame is ended, the run reads as raised with the stuck
    words -- a Lua run's on the line it was on -- and the board answers and
    runs a cart after it. Returns the error text."""
    title = STUCK[runtime][0]
    board.pyval("__import__('moy_play').watch(%d)" % STUCK_BUDGET_MS, strict=True)
    try:
        line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
        assert line is not None and "no cart match" not in line, line
        try:
            # the frame's end, within the budget and the poll's 3 s
            end = time.time() + STUCK_BUDGET_MS / 1000.0 + 3.0
            st = board.state(keys=("cart", "cart_error"))
            while "stuck" not in (st.get("cart_error") or "") and time.time() < end:
                board.drain(0.2)
                st = board.state(keys=("cart", "cart_error"))
            err = st.get("cart_error") or ""
            assert st.get("cart") == title, st.get("cart")
            assert "stuck: one frame ran over 2 s" in err, st
            if runtime == "lua":
                assert "cart:7:" in err or "cart:8:" in err, err
            info = board.pyval("__import__('moy_play').info()", strict=True)
            assert info[14] is True, info
            print("\nSTUCK %s: %r" % (runtime, err))
        finally:
            board.leave_cart()
    finally:
        board.pyval("__import__('moy_play').watch(0)", strict=True)
    _runs_clean(board, "Sakura Lua")
    return err


# -- the timed lanes (native/moy_wasm/moy_wasm_session.h, the P4s) -------------
#
# lanes.moy's moy_audio fills the render-ahead ring and its moy_timer asks for
# every millisecond; lanes_runaway.moy's moy_audio spins after its 200th call,
# which the deadline monitor strikes, muting the ring, while the timer lane
# and the cart run on. Each runs AOT (its module built for this board's chip)
# and interpreted (a copy with none).

LANES = {("aot", False): "Lanes Wasm", ("aot", True): "Lanes Runaway Wasm",
         ("interp", False): "Lanes Interp", ("interp", True): "Lanes Runaway Interp"}


def timed_lanes_run(board, tier, runaway):
    """The lanes cart for `tier` ("aot" or "interp"), run for three seconds:
    both lanes ran, the timer near its asked-for rate and the audio lane
    keeping the ring fed -- or, for the runaway, the audio lane struck at its
    deadline with the ring muted while the timer lane and the cart run on.
    Returns moy_wasm.tlanes()."""
    title = LANES[(tier, runaway)]
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
    assert line is not None and "no cart match" not in line, line
    try:
        board.drain(3.0)
        st = board.state()
        assert st.get("cart") == title, st.get("cart")
        assert not st.get("cart_error"), st["cart_error"]
        lanes = board.pyval("__import__('moy_wasm').tlanes()", strict=True)
        ring = board.pyval("__import__('moy_audio').snd_counts()", strict=True)
        print("\nLANES %s%s: %r ring %r" % (tier, " runaway" if runaway else "", lanes, ring))
        audio, timer = lanes
        assert audio[1] and timer[1], lanes
        assert timer[2] > 1000 and not timer[5], timer
        if runaway:
            assert audio[5] and audio[6].startswith("deadline"), audio
            assert audio[2] == 200 and ring[4] == 0, (audio, ring)
        else:
            assert audio[3] > 22050 and not audio[5], audio
            assert ring[4] == 1 and ring[5] == 512, ring
        return lanes
    finally:
        board.leave_cart()


INTERP_NOTICE_TITLE = "Running slowly"
# The sub-line by cause (runtime/run/player.py's INTERP_NOTICE_SUB, duplicated
# here because this file drives a real board over serial rather than
# importing the runtime): "missing" covers no module for this console at
# all, one built for another chip, and one left over from an older format --
# every one of those is simply the wrong file name to this console, so the
# Player cannot tell them apart and shows the same "missing" line; a
# module that matched this console's name but carried no signature, its cart
# not granted "full_access", is "unsigned"; one whose load stopped on a helper
# this firmware does not register is "firmware". The words are the shell's
# strings (`slow.<cause>`, native/moy_spine/strings/en.json).
INTERP_NOTICE_SUB = {c: json.loads((ROOT / "native" / "moy_spine" / "strings" / "en.json")
                                   .read_text())["strings"]["slow." + c]
                     for c in ("missing", "unsigned", "firmware")}


def _runs_on_interpreter(board, title, check=None, cause="missing"):
    """`title` runs clean (no blocking notice, no error) AND landed on the
    interpreter tier: `ws.run.player.lua.interp` is true and the short system
    notice (`runtime/shell/console_notices.py`'s `_draw_notice`, the "MOYBYTE
    UPDATED" banner, never the achievement toast) named it with the sub-line
    `cause` says, exactly the same as a cart with no module at all
    (native/moy_wasm/README.md, "A cart survives its firmware",
    2026-09-30). Returns the notice (title, sub)."""
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    try:
        st = cart_up(board)
        assert st.get("cart") == title, st.get("cart")
        assert not st.get("cart_error"), st["cart_error"]
        assert not st.get("notice"), st["notice"]
        assert board.pyval("bool(ws.run.player.lua.interp)", strict=True) is True
        notice = board.pyval("list(ws.notice_up[:2]) if ws.notice_up else None",
                             strict=True)
        assert notice == [INTERP_NOTICE_TITLE, INTERP_NOTICE_SUB[cause]], notice
        if check is not None:
            check(board)
    finally:
        board.leave_cart()
    if glass.has("speaker"):
        # the run's speaker streams went with it, the one its refused
        # module's open took before the interpreter's included
        ring = board.pyval("__import__('moy_audio').snd_counts()", strict=True)
        assert ring is None or ring[4] == 0, ring
    return notice


def wasm_par_matches_items_in_order(board, lanes=1, seconds=5.0):
    """The Par Wasm fixture from the launcher (tests/fixtures/wasm/par.moy):
    each frame it hands par eight items, runs the same eight in order itself
    and counts the bytes that differ, the items that did not get their own
    stack pointer and the frames after which the caller's did not come back
    -- all 0 over every frame, with this board's `lanes` lanes having run
    items beside the calling core (moy_wasm.lanes(): work handed over, and
    not all of it taken back unstarted). Returns (frames, [lane stats])."""
    pm = ("(lambda a: (__import__('moycore').pmem_image(a), list(a)[:5])[1])"
          "(__import__('array').array('i', bytearray(1024)))")
    got = {}

    def _probe(b):
        b.pyval("__import__('moy_wasm').lanes()", timeout=30, strict=True)
        b.drain(seconds)
        got["pm"] = b.pyval(pm, timeout=30, strict=True)
        got["lanes"] = b.pyval("__import__('moy_wasm').lanes()", timeout=30, strict=True)
    _runs_clean(board, WASM_CARTS["par"], check=_probe)
    diff, frames, bad_sp, bad_caller = got["pm"][:4]
    assert frames >= 10, got
    assert (diff, bad_sp, bad_caller) == (0, 0, 0), got
    stats = got["lanes"]
    assert len(stats) == lanes, stats
    for jobs, taken_back, _wait, run_us in stats:
        assert jobs > taken_back and run_us > 0, stats
    print("\nPAR %s: %d frames, lanes %s" % (board.expect_board, frames, stats))
    return frames, stats


def wasm_too_big_cart_opens_the_notice(board, board_dir):
    """The huge fixture declares 40 MB of linear memory, more than any board
    has: launching it opens the fit notice -- naming the cart, what it needs
    and what this board has free -- where an error panel used to be, and the
    board stays healthy: the hello cart runs after it and reads its greeting,
    the file-read path the loader fix is guarded by. Returns (notice, need,
    have). The hello cart's read is checked through the VM, so the check
    starts where hello keeps it (`_fits_beside_the_vm`), and the huge
    launch leaves that room as it found it."""
    import tempfile
    _fits_beside_the_vm(board, WASM_CARTS["hello"])
    chip = _wasm_chip(board_dir)
    tmp = tempfile.mkdtemp(prefix="moy_wasm_huge_")
    out = os.path.join(tmp, "huge.moy")
    wasm_build(ROOT / "tests" / "fixtures" / "wasm" / "huge.moy", out, chips=(chip,))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    _push_one_shot(board, board_dir, out, root.rstrip("/") + "/wasm_huge.moy")
    board.pyval(RESCAN, timeout=60)
    need, have = wasm_fit(board, HUGE_TITLE)
    assert need[0] > have[0], (need, have)
    notice = _notice_on_launch(board, HUGE_TITLE)
    print("\nWASM fit notice: %r (footprint %r, free %r)" % (notice, need, have))
    fit = board.pyval(_FIT % WASM_CARTS["hello"], strict=True)
    assert fit is None or (fit[0] <= fit[2] and fit[1] <= fit[3]), (
        "after the fit notice, Hello Wasm no longer fits beside the VM: %r" % (fit,))
    _runs_clean(board, WASM_CARTS["hello"], check=hello_read_its_greeting)
    return notice, need, have


# -- a cart whose imports the table refuses ----------------------------------------
#
# Older Wasm (tests/fixtures/wasm/older.moy) imports `touch` at level 1's
# type, which this console's table holds at another: the update notice, never
# a load. The Player holds the imports to the table before the kernel's
# launch, whose verdict may stop the VM, so the VM never stops for it.

OLDER_TITLE = "Older Wasm"
UPDATE_TEXT = json.loads((ROOT / "native" / "moy_spine" / "strings" / "en.json")
                         .read_text())["strings"]["update.text"]


def wasm_refused_imports_keep_the_vm(board, board_dir, stopped=False):
    """Older Wasm, run from the launcher, opens the update notice with
    nothing loaded and no run launched in the kernel. With `stopped`, every
    compiled cart's fit reads as failing (`vmstop force`), so the kernel
    would stop the VM for it: the VM stays up all the same (no "STOP" line),
    and the console answers and runs the hello cart after it. Returns the
    notice."""
    import tempfile
    chip = _wasm_chip(board_dir)
    tmp = tempfile.mkdtemp(prefix="moy_wasm_older_")
    out = os.path.join(tmp, "older.moy")
    wasm_build(ROOT / "tests" / "fixtures" / "wasm" / "older.moy", out, chips=(chip,))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    _push_one_shot(board, board_dir, out, root.rstrip("/") + "/wasm_older.moy")
    board.pyval(RESCAN, timeout=60)
    if stopped:
        line = board.cmd("vmstop force", wait_for="REMOTE vmstop")
        assert line is not None and "force" in line, line
    try:
        n0 = len(board.lines)
        last = board.pyval("__import__('moy_play').info()", strict=True)
        notice = _notice_on_launch(board, OLDER_TITLE, UPDATE_TEXT)
        assert not any("STOP" in ln for ln in board.lines[n0:]), board.lines[n0:]
        assert board.pyval("__import__('moy_play').info()", strict=True) == last
    finally:
        if stopped:
            board.cmd("vmstop need", wait_for="REMOTE vmstop")
    _runs_clean(board, WASM_CARTS["hello"], check=hello_read_its_greeting)
    return notice


# -- a cart built for a newer console --------------------------------------------
#
# A compiled cart importing a name this board's import table lacks is refused
# at launch with a plain notice naming it -- never a load error, never a trap
# when the cart first calls it. The Player holds the module's imports to the
# engine's table (`moycore.wasm_table`) before anything loads.


# -- a cart that runs out of native stack ------------------------------------
#
# A compiled cart's native stack is its session thread's own, and the AOT
# code checks it at every entry against the boundary the session handed the
# runtime (native/moy_wasm/README.md). A trap there names the numbers the
# check compared (modmoy_wasm.c's stack_note), so one that should not have
# fired says why.

DEEP_TITLE = "Deep Wasm"
STACK_NOTE = re.compile(r"native stack overflow \[stack 0x[0-9a-f]+\+(\d+) bound \+(\d+) "
                        r"set \+(\d+) free (\d+) frame (\d+) (here|elsewhere)\]")
STACK_GUARD = 2048          # modmoy_wasm.c's MOY_WASM_STACK_GUARD


def wasm_deep_recursion_traps_with_its_numbers(board, board_dir):
    """The deep fixture recurses without end on its second frame: the native
    stack check traps it -- "native stack overflow", never a real overflow --
    and the trap says the env held the boundary it was handed, the guard above
    the session thread's stack, and was entered on that thread. The board
    stays healthy: the hello cart runs after it and reads its greeting.
    Returns the note's numbers."""
    import tempfile
    chip = _wasm_chip(board_dir)
    tmp = tempfile.mkdtemp(prefix="moy_wasm_deep_")
    out = os.path.join(tmp, "deep.moy")
    wasm_build(ROOT / "tests" / "fixtures" / "wasm" / "deep.moy", out, chips=(chip,))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    _push_one_shot(board, board_dir, out, root.rstrip("/") + "/wasm_deep.moy")
    board.pyval(RESCAN, timeout=60)
    err = _wasm_run_error(board, DEEP_TITLE)
    m = STACK_NOTE.search(err)
    assert m, err
    shift, bound, given, free, frame = (int(g) for g in m.groups()[:5])
    assert bound == given == STACK_GUARD, err
    assert m.group(6) == "here", err
    assert shift < STACK_GUARD and frame < STACK_GUARD, err
    print("\nWASM deep recursion: %r" % err)
    _runs_clean(board, WASM_CARTS["hello"], check=hello_read_its_greeting)
    return shift, bound, given, free, frame


DEEP_INIT_TITLE = "Deep Init"
DEEP_INIT_FOLDER = "wasm_deep_init.moy"


def _deep_init_push(board, board_dir):
    """Deep Init (tests/fixtures/wasm/deep_init.moy: Deep Wasm's recursion in
    _init) built for this board's chip and pushed; the cart's path on the
    board. Its written "inits" outlives the push (cart_files.py)."""
    import tempfile
    chip = _wasm_chip(board_dir)
    tmp = tempfile.mkdtemp(prefix="moy_wasm_deep_init_")
    out = os.path.join(tmp, "deep_init.moy")
    wasm_build(ROOT / "tests" / "fixtures" / "wasm" / "deep_init.moy", out, chips=(chip,))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board_dir, out, root + "/" + DEEP_INIT_FOLDER)
    board.pyval(RESCAN, timeout=60)
    return root + "/" + DEEP_INIT_FOLDER


def _deep_init_inits(board, path):
    """How many times Deep Init's _init has run: the byte in its written
    "inits" (mod 256), 0 before it was ever written."""
    board.pyexec("def _deep_inits(p):\n"
                 "    try:\n"
                 "        with open(p, 'rb') as f:\n"
                 "            return f.read(1)\n"
                 "    except OSError:\n"
                 "        return b''\n", strict=True)
    got = board.pyval("ws.with_sd(lambda: ws._g['_deep_inits'](__import__('cart_files')"
                      ".folder_of(%r) + '/inits'))" % path, timeout=30, strict=True)
    return got[0] if got else 0


def _assert_stack_trap(err):
    assert "native stack overflow" in err and STACK_NOTE.search(err), err
    assert "wasm_open wants" not in err and "operand stack" not in err, err


def wasm_init_trap_is_the_carts_own_error(board, board_dir, stopped=False):
    """Deep Init traps in _init, after its module loaded: the trap is the
    cart's own error -- "native stack overflow" with the note the stack check
    names its numbers in -- never a retry on the interpreter, which would run
    _init a second time or be refused by the session still open. Its written
    "inits" counts one more run. With `stopped`, the run is the S3s' with the VM down
    (`vmstop force`, native/moy_play/moy_play_stop.c), which the board prints
    as "STOP error:"; the run ends there and the VM comes back by itself, with
    nothing pressed, and opens the cart on the Player's panel with that
    error. The hello cart runs after it. Returns the error."""
    path = _deep_init_push(board, board_dir)
    before = _deep_init_inits(board, path)
    if not stopped:
        err = _wasm_run_error(board, DEEP_INIT_TITLE)
    else:
        line = board.cmd("vmstop force", wait_for="REMOTE vmstop")
        assert line is not None and "force" in line, line
        try:
            n0 = len(board.lines)
            board.ser.write(("run %s\r\n" % DEEP_INIT_TITLE.lower()).encode())
            board.ser.flush()
            said, at = _line_since(board, n0, "STOP error:", 60)
            assert said is not None, "the stop never said its error"
            err = said.split("STOP error:", 1)[1].strip()
            assert _said_since(board, at, "STOP 1/1 ended", 30), "the VM never came back"
            st = _stopped_panel(board)
            assert st.get("cart") == DEEP_INIT_TITLE and st.get("cart_error") == err, st
            board.leave_cart()
        finally:
            board.cmd("vmstop need", wait_for="REMOTE vmstop")
    _assert_stack_trap(err)
    assert _deep_init_inits(board, path) == (before + 1) % 256, err
    print("\nWASM init trap%s: %r" % (" (VM down)" if stopped else "", err))
    _runs_clean(board, WASM_CARTS["hello"], check=hello_read_its_greeting)
    return err


# -- Doom, the published cart (on_glass.published) -------------------------------
#
# What they hold: the cart runs from the launcher, the frame Doom renders at
# each named gametic is the frame the host renders there (frames.py; the
# attract loop's transitions excluded by name), and the run's median drawn
# fps holds the floor a suite pins.

DOOM_TICS = 3000


def _frames():
    import importlib.util
    path = ROOT / "experiments" / "wasm_aot" / "doom" / "frames.py"
    spec = importlib.util.spec_from_file_location("doom_frames", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_DOOM_HOST = {}


def doom_host_crcs(tics=DOOM_TICS):
    """The host run's frame CRCs of the published cart, once per session."""
    if tics not in _DOOM_HOST:
        _DOOM_HOST[tics] = _frames().host_crcs(cart=published_cart("doom"), tics=tics)[0]
    return _DOOM_HOST[tics]


# A file doom1.wad's size (4196020 bytes): what regressed "the board did not
# arm the raw upload (no reply)" -- push_cart's already-current check read a
# file that size whole instead of in pieces, long past `cmd`'s 30s wait, whose
# retry then queued a second whole read behind the first and starved the
# `recv` meant to arm the upload right after. On a throwaway cart folder,
# never doom.moy, so an installed Doom is never put at risk here. Pushing the
# file once (there is nothing on the board under this name, so this is this
# test's "changed") and once more unchanged exercises both sides. The send is
# the store's pace -- about a minute for 4MB on a P4's flash, seconds on an SD
# card -- and the skip is one hash on the board.
BIG_PUSH_NAME = "_bigpush.moy"
BIG_PUSH_SIZE = 4196020


def big_push_skips_when_current_and_sends_when_changed(board, board_dir):
    """Push BIG_PUSH_SIZE bytes to a throwaway cart, confirm the board's own
    hash agrees, then push the SAME bytes again and confirm nothing goes back
    over the wire. Returns (send_s, skip_s). Removes the throwaway cart
    whether this passes or raises."""
    import hashlib
    import shutil
    import tempfile
    import time
    import push_cart as pc
    from tools import board_config

    tmp = tempfile.mkdtemp(prefix="moy_bigpush_")
    local = os.path.join(tmp, BIG_PUSH_NAME)
    os.mkdir(local)
    path = os.path.join(local, "big.bin")
    data = bytes((i * 2654435761 + 1) % 256 for i in range(BIG_PUSH_SIZE))
    with open(path, "wb") as f:
        f.write(data)

    ser = board_config.load(board_dir)["serial"]
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    # A store without the room is the board's storage, as for Doom: a 16 MB
    # P4's internal store, with no card in the slot, holds no doom1.wad.
    st = board.pyval("__import__('os').statvfs(%r)" % root, timeout=30, strict=True)
    if st[0] * st[3] < BIG_PUSH_SIZE:
        shutil.rmtree(tmp, ignore_errors=True)
        pytest.skip("the cart store at %s has %d bytes free and the file is %d: "
                    "the store cannot hold it" % (root, st[0] * st[3], BIG_PUSH_SIZE))
    dest = root.rstrip("/") + "/" + BIG_PUSH_NAME
    file_dest = dest + "/big.bin"
    try:
        link = pc.raw_link(board, ser)
        assert pc.install(board, pc.HELPERS), "could not install the upload helpers"
        board.pyval("ws._g['_mkdirs'](%r)" % [dest])

        t0 = time.time()
        assert pc.push_file_raw(board, path, file_dest, link) is True, (
            "a file with nothing on the board under its name must be sent")
        send_s = time.time() - t0
        want = hashlib.sha256(data).hexdigest()[:12]
        got = board.pyval("ws._g['_sha'](%r)" % file_dest, timeout=60,
                          strict=True)
        assert got == want, (got, want)

        t0 = time.time()
        assert pc.push_file_raw(board, path, file_dest, link) is False, (
            "an unchanged big file must be skipped, not resent")
        skip_s = time.time() - t0
        assert skip_s < 20, (
            "the already-current check took %.1fs: it read the file whole "
            "again instead of in pieces" % skip_s)
    finally:
        board.pyexec("""
import os
try: os.remove(%r)
except Exception: pass
try: os.rmdir(%r)
except Exception: pass
""" % (file_dest, dest))
        shutil.rmtree(tmp, ignore_errors=True)
    return send_s, skip_s


def doom_frames_match_the_host(board, board_dir, tics=DOOM_TICS, short=None, floor=None):
    """Doom from the launcher, WiFi off, until gametic `tics`: every frame CRC
    the board records at a named gametic is the host's, outside the named
    transitions, and the median drawn fps over the run is at least `floor`
    when one is given. Returns (median drawn fps, compared, excluded).
    `short` is the reason a board's cart-runtime reserve cannot hold the
    cart, which skips it -- the floor verdict, stated where the board's suite
    calls this. The caller has Doom on the store (the `doom` fixture)."""
    import time
    from runtime.perf_line import parse_perf
    if short:
        pytest.skip(short)
    frames = _frames()
    need, have = wasm_fit(board, "Doom")
    print("\nDOOM fit: footprint %r, free %r" % (need, have))
    host = doom_host_crcs(tics)
    assert board.state().get("wifi_held") == rest_holders(board), \
        "WiFi is held: not a cart's state"
    pm = ("(lambda a: (__import__('moycore').pmem_image(a), list(a))[1])"
          "(__import__('array').array('i', bytearray(1024)))")
    with perf_diag(board):             # its fps is read off PERF
        line = board.cmd("run doom", wait_for="REMOTE run", timeout=60)
        assert line is not None and "no cart match" not in line, line
        try:
            board.drain(5.0)
            n0 = len(board.lines)
            end = time.time() + tics / 35.0 * 3 + 60
            while True:
                st = board.state(timeout=30)
                assert st.get("cart") == "Doom", st.get("cart")
                assert not st.get("cart_error"), st["cart_error"]
                assert not st.get("notice"), st["notice"]
                img = board.pyval(pm, timeout=30, strict=True)
                if img[frames.PM_GAMETIC] >= tics:
                    break
                assert time.time() < end, "gametic %d of %d" % (img[frames.PM_GAMETIC], tics)
                board.drain(5.0)
            got = [parse_perf(ln) for ln in board.perf_lines(n0)]
        finally:
            board.leave_cart()
            board.drain(1.5)
    assert not frames.error(img), frames.error(img)
    mine = frames.crcs(img)
    compared, skipped = [], []
    for tic, crc in sorted(host.items()):
        why = frames.excluded(tic)
        if why:
            skipped.append((tic, why))
            continue
        assert mine.get(tic) == crc, "gametic %d: board %08x, host %08x" % (
            tic, mine.get(tic, 0), crc)
        compared.append(tic)
    drawn = sorted([g["fps"][0] for g in got if g.get("cart") == "Doom"][1:])
    fps = drawn[len(drawn) // 2] if drawn else None
    print("\nDOOM frames: %d gametics match the host, excluded %r; drawn fps %s"
          % (len(compared), skipped, drawn))
    assert compared, "no gametic compared"
    if floor is not None:
        assert fps is not None and fps >= floor, (
            "Doom drew %s fps over the run, under the floor %s" % (fps, floor))
    return fps, compared, skipped


# A compiled cart's frame to the glass from its own memory (moy_fold.h's frame
# fold, on the banded boards). The proof re-arms the fold, between two frames,
# over the copy of the last frame the flush was handed, writes the composite
# that frame makes into the back buffer in Python -- the bezel, then every pixel
# through the frame's own palette or byte swap -- and has the panel module
# synthesize every band from the fold and compare it with the same band
# gathered from that buffer (`fold_test`): 0 differing bytes, on the chip.

_FRAME_FOLD_PROOF = """
def _ff_proof():
    import moy_alloc
    cf = ws.run.cart_frame
    comp = ws.comp
    gc = ws.run.canvas
    gw = gc.w
    gh = gc.h
    fmt = cf.fmt
    ox, oy, scale = ws.wm.viewport()
    fbw, fbh = comp.size()
    comp.fold_fence()
    comp.snap_fence()
    n = gw * gh * (1 if fmt == 2 else 2)
    frame = memoryview(cf._scratch)[cf.kept_off:cf.kept_off + n]
    scr = moy_alloc.alloc(len(cf._scratch), moy_alloc.MEMORY_SPIRAM | moy_alloc.MEMORY_DMA)
    back = comp._back
    fb = comp._fbs[back]
    try:
        comp.frame_fold(frame, fmt, cf.lut if fmt == 2 else None, scr, gw, gh,
                        0, 0, gw, gh, ox, oy, scale, None, None)
        comp.snap_fence()
        bz = ws.sys_canvas.bezel_wire()
        z = bytes((bz & 0xFF, bz >> 8)) * fbw
        for y in range(fbh):
            fb[2 * fbw * y:2 * fbw * (y + 1)] = z
        lut = cf.lut
        row = bytearray(2 * gw * scale)
        for y in range(gh):
            if fmt == 2:
                for x in range(gw):
                    v = lut[frame[y * gw + x]]
                    for s in range(scale):
                        i = 2 * (x * scale + s)
                        row[i] = v & 0xFF
                        row[i + 1] = v >> 8
            else:
                for x in range(gw):
                    j = 2 * (y * gw + x)
                    for s in range(scale):
                        i = 2 * (x * scale + s)
                        row[i] = frame[j + 1]
                        row[i + 1] = frame[j]
            for s in range(scale):
                a = 2 * ((oy + y * scale + s) * fbw + ox)
                fb[a:a + len(row)] = row
        return comp._lcd.fold_test(back)
    finally:
        comp.disarm_scale_fold()
        moy_alloc.free(scr)
"""


# moy_wasm.fit's (need, block, free, largest) for the cart titled %r, the
# caches its load would drop dropped first: the reading the launch's VM-stop
# verdict makes (native/moy_play/moy_play_stop.c), which keeps the VM up
# where the need fits.
_FIT = ("(lambda c: __import__('moy_wasm').fit(c['path'], c.get('main', 'main.wasm'), "
        "c['memory'], True))(next(c for c in ws.carts.all if c.get('title') == %r))")


def _fits_beside_the_vm(board, title):
    """`title`, a compiled cart, keeps the VM up when it launches, however
    long the session has run (#389, THE SOAK): what the verdict reads, with
    the caches the load would drop dropped first, fits its need."""
    fit = board.pyval(_FIT % title, timeout=20, strict=True)
    assert fit is None or (fit[0] <= fit[2] and fit[1] <= fit[3]), (
        "%s needs %d B (a block of %d) beside the VM, which has %d (%d)"
        % ((title,) + tuple(fit)))


def compiled_frames_go_to_the_glass_from_the_cart(board, title, fmt,
                                                  seconds=6.0):
    """The frame fold on a banded board, on the console's frame: run `title`
    from the launcher with the FPS chip on -- the default, and an opaque rect
    over every frame -- and the kernel's front held off (its own fold is
    a_compiled_run_shows_its_frames_in_front's), and every frame it draws is
    folded from the cart's memory (the frame fold's count climbs with the
    fold's own), the snapshot DMA takes them all and never times out, frames
    are in layout `fmt` (1 blit565, 2 blit), and the proof above reads 0.
    Returns the frames folded in `seconds`."""
    assert board.state().get("wifi_held") == rest_holders(board), \
        "WiFi is held: not a cart's state"
    _fits_beside_the_vm(board, title)
    st = board.state()
    fps_was = board.pyval("ws.show_fps", strict=True)
    board.pyexec("ws.show_fps = True\nws._g['_bind_was'] = ws.front_bind\n"
                 "ws.front_bind = lambda: False", strict=True)
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
    assert line is not None and "no cart match" not in line, line
    try:
        cart_up(board, title, most=3.0)
        st = board.state()
        assert st.get("cart") == title and not st.get("cart_error"), st
        snaps0 = board.pyval("ws.comp.snap_stats()", strict=True)
        f0, ff0 = st["fold"], st["ffold"]
        board.drain(seconds)
        st = board.state()
        f1, ff1 = st["fold"], st["ffold"]
        snaps1 = board.pyval("ws.comp.snap_stats()", strict=True)
        assert board.pyval("ws.run.cart_frame.fmt", strict=True) == fmt
        assert board.pyexec(_FRAME_FOLD_PROOF, strict=True)
        bad = board.pyval("ws._g['_ff_proof']()", timeout=120, strict=True)
    finally:
        board.leave_cart()
        board.pyexec("ws.show_fps = %r\nws.front_bind = ws._g['_bind_was']"
                     % bool(fps_was))
    print("\nFRAME FOLD %s: folded %d of %d flushes' folds in %.0fs, snap %r -> %r, "
          "proof %r" % (title, ff1 - ff0, f1 - f0, seconds, snaps0, snaps1, bad))
    assert ff1 - ff0 > 0, "no frame was folded from the cart's memory"
    assert ff1 - ff0 >= f1 - f0 - 1, (
        "folds %d, frame folds %d: frames settled into the canvas" % (f1 - f0,
                                                                     ff1 - ff0))
    assert snaps1[2] == snaps0[2], "a snapshot copy timed out"
    assert snaps1[1] == snaps0[1], "a snapshot was a CPU copy"
    assert bad == 0, "the folded frame differs from its composite: %d bytes" % bad
    return ff1 - ff0


# A compiled cart's direct-colour frame on a P4: the PPA scales it from the
# cart's memory and the GDMA snapshots it into the run's scratch
# (device/p4_canvas.py, present_frame). The proof, between two frames: no blit
# wrote the game canvas while the cart drew frame after frame; settling the
# kept snapshot puts exactly its bytes into the canvas; and, on a board whose
# composite lands in a scan buffer as it is (`glass`, the Waveshare), the game
# rect on the buffer last composited is byte for byte the PPA's scale of that
# snapshot -- rows above the console's patches (the FPS chip, the perf HUD
# line), which come from the canvas.

_P4_FRAME_PROOF = """
def _p4_canvas_crc(rows):
    import binascii
    gc = ws.run.canvas
    return binascii.crc32(memoryview(gc._buf)[:2 * gc.w * rows])

def _p4_frame_proof(glass):
    import binascii, moy_alloc, moy_ppa
    cf = ws.run.cart_frame
    comp = ws.comp
    gc = ws.run.canvas
    sc = ws.sys_canvas
    gw = gc.w
    gh = gc.h
    n = 2 * gw * gh
    moy_ppa.sync()
    moy_ppa.snap_wait()
    kept = cf.kept_view(cf._scratch, cf.kept_off, n)
    bad = -1
    if glass:
        win = ws.wm.windows.get("desktop")
        ox, oy, scale = ws.wm._player_view(win)
        fbw, fbh = comp.size()
        dst = moy_alloc.alloc(2 * fbw * fbh, moy_alloc.MEMORY_SPIRAM | moy_alloc.MEMORY_DMA)
        try:
            moy_ppa.blit_scale(dst, fbw, fbh, ox, oy, kept, gw, gh, scale)
            fb = comp._fbs[(comp._back - 1) % len(comp._fbs)]
            bad = 0
            for y in range(oy, oy + int((gh - 24) * scale)):
                a = 2 * (y * fbw + ox)
                b = a + 2 * int(gw * scale)
                if fb[a:b] != dst[a:b]:
                    bad += sum(1 for i in range(a, b) if fb[i] != dst[i])
        finally:
            moy_alloc.free(dst)
    want = binascii.crc32(kept)
    cf.settle()
    return (bad, binascii.crc32(gc._buf) == want)
"""


def p4_compiled_frames_go_to_the_glass_from_the_cart(board, title, glass,
                                                     seconds=4.0):
    """A P4's frame path for a blit565 cart: run `title` from the launcher
    with the FPS chip on (an opaque rect over every frame), and every frame
    it draws is snapshotted by the GDMA (no memcpy, no timeout), the game
    canvas above the chip is never written while the frames change, and the
    proof above reads 0 and a settle that reproduces the snapshot. Returns
    the snapshots taken in `seconds`."""
    assert board.state().get("wifi_held") == rest_holders(board), \
        "WiFi is held: not a cart's state"
    fps_was = board.pyval("ws.show_fps", strict=True)
    board.pyexec("ws.show_fps = True", strict=True)
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
    assert line is not None and "no cart match" not in line, line
    try:
        st = cart_up(board, title, most=3.0)
        assert st.get("cart") == title and not st.get("cart_error"), st
        assert board.pyexec(_P4_FRAME_PROOF, strict=True)
        rows = "ws.run.canvas.h - 24"
        crc0 = board.pyval("ws._g['_p4_canvas_crc'](%s)" % rows, strict=True)
        snaps0 = board.pyval("__import__('moy_ppa').snap_stats()", strict=True)
        f0 = st["frames"]
        board.drain(seconds)
        st = board.state()
        f1 = st["frames"]
        snaps1 = board.pyval("__import__('moy_ppa').snap_stats()", strict=True)
        crc1 = board.pyval("ws._g['_p4_canvas_crc'](%s)" % rows, strict=True)
        assert board.pyval("ws.run.cart_frame.fmt", strict=True) == 1
        bad, settled = board.pyval("ws._g['_p4_frame_proof'](%r)" % bool(glass),
                                   timeout=120, strict=True)
    finally:
        board.leave_cart()
        board.pyexec("ws.show_fps = %r" % bool(fps_was))
    print("\nP4 FRAMES %s: %d snapshots over %d frames in %.0fs, snap %r -> %r, "
          "glass %r, settle %r" % (title, snaps1[0] - snaps0[0], f1 - f0,
                                   seconds, snaps0, snaps1, bad, settled))
    assert snaps1[0] - snaps0[0] >= (f1 - f0) // 2 > 0, (
        "the frames were not snapshotted from the cart's memory")
    assert snaps1[1] == snaps0[1], "a snapshot was a CPU copy"
    assert snaps1[2] == snaps0[2], "a snapshot copy timed out"
    assert crc1 == crc0, "a blit565 frame was written into the game canvas"
    assert settled, "the settled canvas is not the snapshot"
    if glass:
        assert bad == 0, "the glass differs from the snapshot's scale: %d bytes" % bad
    return snaps1[0] - snaps0[0]


# A compiled run in the kernel's front with the VM up (moy_glass.front's
# frame op, native/moy_play/moy_play.h): its frames go to the glass from the
# cart's memory in C. The proof, between two front frames, over the copy the
# front kept (`moy_glass.front_stats`: how many it showed, where the last
# copy sits in the run's scratch, its layout) and the game rect it was bound
# to: on a DSI board ("dsi") the buffer the last frame drew into holds, in
# that rect, byte for byte the PPA's scale of the copy; on the rotated one
# ("rot") the scan buffer it was shown in holds the PPA's scale and rotate of
# it; on a banded panel ("fold") the fold over the copy synthesizes the bands
# of the CPU composite of it. Each is taken again one pixel off, which must
# differ. Every family: the copy settles into the canvas exactly.

_FRONT_FRAME_PROOF = """
def _ff_rect():
    wm = ws.wm
    r = getattr(ws, 'render_scale', 1)
    if getattr(wm, 'mode', None) == 'desktop':
        ox, oy, scale = wm._player_view(wm.windows['desktop'])
    else:
        ox, oy, scale = wm.viewport()
    return ox * r, oy * r, scale * r

def _front_frame_proof(kind, shift):
    import binascii, moy_glass
    cf = ws.run.cart_frame
    comp = ws.comp
    gc = ws.run.canvas
    gw, gh = gc.w, gc.h
    st = moy_glass.front_stats()
    off, fmt = st[1], st[2]
    n = gw * gh * (1 if fmt == 2 else 2)
    kept = memoryview(cf._scratch)[off:off + n]
    ox, oy, scale = _ff_rect()
    bad = -1
    if kind == 'fold':
        import array, moy_alloc
        comp.fold_fence()
        comp.snap_fence()
        fbw, fbh = comp.size()
        scr = moy_alloc.alloc(len(cf._scratch), moy_alloc.MEMORY_SPIRAM | moy_alloc.MEMORY_DMA)
        back = comp._back
        fb = comp._fbs[back]
        # The palette the front resolved: the fold's own copy, after the
        # frame's 64-aligned span (the console never saw this frame's).
        tail = (off + n + 63) & ~63
        lut = array.array('H', bytes(memoryview(cf._scratch)[tail:tail + 512]))
        try:
            comp.frame_fold(kept, fmt, lut if fmt == 2 else None, scr, gw, gh,
                            0, 0, gw, gh, ox, oy, scale, None, None)
            comp.snap_fence()
            bz = ws.sys_canvas.bezel_wire()
            z = bytes((bz & 0xFF, bz >> 8)) * fbw
            for y in range(fbh):
                fb[2 * fbw * y:2 * fbw * (y + 1)] = z
            row = bytearray(2 * gw * scale)
            for y in range(gh):
                for x in range(gw):
                    if fmt == 2:
                        v = lut[kept[y * gw + x]]
                        lo, hi = v & 0xFF, v >> 8
                    else:
                        j = 2 * (y * gw + x)
                        lo, hi = kept[j + 1], kept[j]
                    for s in range(scale):
                        row[2 * (x * scale + s)] = lo
                        row[2 * (x * scale + s) + 1] = hi
                for s in range(scale):
                    a = 2 * ((oy + y * scale + s) * fbw + ox + shift)
                    m = min(len(row), len(fb) - a)
                    fb[a:a + m] = row[:m]
            bad = comp._lcd.fold_test(back)
        finally:
            comp.disarm_scale_fold()
            moy_alloc.free(scr)
        return bad
    import moy_alloc, moy_ppa
    moy_ppa.sync()
    moy_ppa.snap_wait()
    if kind == 'dsi':
        fbw, fbh = comp.size()
        fb = comp._fbs[(comp._back - 1) % len(comp._fbs)]
        x0, y0, w, h = ox, oy, int(gw * scale), int(gh * scale)
        down = shift if oy + h + shift <= fbh else 0     # or across, where it fills the height
        dst = moy_alloc.alloc(2 * fbw * fbh, moy_alloc.MEMORY_SPIRAM | moy_alloc.MEMORY_DMA)
        try:
            moy_ppa.blit_scale(dst, fbw, fbh, ox + shift - down, oy + down, kept, gw, gh, scale)
            bad = _ff_diff(fb, dst, fbw, x0, y0, w, h)
        finally:
            moy_alloc.free(dst)
        return bad
    comp.sync()
    pw, ph = comp._pw, comp._ph
    lw, lh = comp._w, comp._h
    angle = comp.angle
    w, h = int(gw * scale), int(gh * scale)
    if angle == 90:
        x0, y0 = oy, lw - (ox + shift) - w
    else:
        x0, y0 = lh - oy - h, ox + shift
    fb = comp._fbs[comp._front]
    dst = moy_alloc.alloc(2 * pw * ph, moy_alloc.MEMORY_SPIRAM | moy_alloc.MEMORY_DMA)
    try:
        moy_ppa.rotate_scale(dst, pw, ph, x0, y0, kept, gw, gh, scale, angle)
        if angle == 90:
            x0, y0 = oy, lw - ox - w
        else:
            x0, y0 = lh - oy - h, ox
        bad = _ff_diff(fb, dst, pw, x0, y0, h, w)
    finally:
        moy_alloc.free(dst)
    return bad

def _ff_diff(fb, dst, stride, x0, y0, w, h):
    bad = 0
    for y in range(y0, y0 + h):
        a = 2 * (y * stride + x0)
        b = a + 2 * w
        if fb[a:b] != dst[a:b]:
            bad += sum(1 for i in range(a, b) if fb[i] != dst[i])
    return bad

def _front_settle_proof(kind):
    import binascii, moy_glass, moycore
    st = moy_glass.front_stats()
    gc = ws.run.canvas
    n = gc.w * gc.h * (1 if st[2] == 2 else 2)
    kept = memoryview(ws.run.cart_frame._scratch)[st[1]:st[1] + n]
    # The front's frame fence first, as its hand-back takes it: the copy
    # of the frame shown last may still be landing.
    if kind == 'fold':
        ws.comp.snap_fence()
    else:
        import moy_ppa
        moy_ppa.snap_wait()
    want = binascii.crc32(kept)
    moycore.frame_settle()
    if st[2] == 2:
        return True
    if kind != 'fold':
        return binascii.crc32(gc._buf) == want
    # An S3 canvas holds the panel's byte order, the cart's frame its own.
    # A front over the whole panel draws the run into the compositor's back
    # buffer, which its present flips; the console's canvas re-points only
    # on its own frames, so the frame shown last is the compositor's.
    buf = gc._buf
    if gc is ws.sys_canvas:
        buf = ws.comp.last_buffer() or buf
    c = memoryview(buf)
    for i in range(0, n, 2):
        if c[i] != kept[i + 1] or c[i + 1] != kept[i]:
            return False
    return True
"""


# What a banner over a run changes: the notifications' generation, the
# unlock banner's and the notice's arming, and whether any of them, the
# notification banner included, is up now. While one is up the front writes
# the run's frames into the canvas under it (moy_play.c's front frame), so a
# window with one in it shows no frame from the cart's memory. A service
# posts them whenever it likes: the T-Deck's Moy Mesh posts one for each
# message a Zero's mesh check sends it over LoRa while a pass runs both
# suites.
_OVERLAY = ("(lambda t, n, up: (n.gen, ws.toast_at, ws._notice_until, up is not None "
            "or t.ticks_diff(ws.toast_until, t.ticks_ms()) > 0 "
            "or t.ticks_diff(ws._notice_until, t.ticks_ms()) > 0))"
            "(__import__('time'), __import__('notifications').NOTES, "
            "__import__('notifications').NOTES.up())")
QUIET_WINDOWS = 4


def _quiet_from(board, most=20.0):
    """`_OVERLAY` once nothing is up over the run (at most `most` s)."""
    end = time.time() + most
    q = board.pyval(_OVERLAY, strict=True)
    while q[3] and time.time() < end:
        board.drain(0.5)
        q = board.pyval(_OVERLAY, strict=True)
    assert not q[3], "a banner stayed up over the run for %.0f s: %r" % (most, q)
    return q


def a_compiled_run_shows_its_frames_in_front(board, title, kind, seconds=4.0):
    """`title`, a compiled cart, plays fullscreen in the kernel's front with
    the VM up: the front is live, the frames it shows from the cart's memory
    (`front_stats`) climb with the frames drawn, the game canvas is never
    written meanwhile, and the proof above for this board's family (`kind`:
    "dsi", "rot" or "fold") reads 0 -- and not 0 one pixel off. Returns the
    frames shown."""
    assert board.state().get("wifi_held") == rest_holders(board), \
        "WiFi is held: not a cart's state"
    _fits_beside_the_vm(board, title)
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
    assert line is not None and "no cart match" not in line, line
    crc = "__import__('binascii').crc32(ws.run.canvas._buf)"
    try:
        end = time.time() + 3.0
        while not board.pyval("__import__('moy_play').front_live()", strict=True) \
                and time.time() < end:
            board.drain(0.2)
        assert board.pyval("__import__('moy_play').front_live()", strict=True), \
            "the run did not take the front"
        assert board.pyexec(_FRONT_FRAME_PROOF, strict=True)
        for _ in range(QUIET_WINDOWS):
            q0 = _quiet_from(board)
            s0 = board.pyval("__import__('moy_glass').front_stats()", strict=True)
            c0 = board.pyval(crc, strict=True)
            f0 = board.state(keys=("frames",))["frames"]
            board.drain(seconds)
            f1 = board.state(keys=("frames",))["frames"]
            s1 = board.pyval("__import__('moy_glass').front_stats()", strict=True)
            c1 = board.pyval(crc, strict=True)
            q1 = board.pyval(_OVERLAY, strict=True)
            if q1[:3] == q0[:3] and not q1[3]:
                break
            print("\nFRONT FRAMES %s: a banner over the window (%r -> %r), measured again"
                  % (title, q0, q1))
        else:
            raise AssertionError("no %.0f s window of %d without a banner over the run"
                                 % (seconds, QUIET_WINDOWS))
        bad = board.pyval("ws._g['_front_frame_proof'](%r, 0)" % kind, timeout=180,
                          strict=True)
        off = board.pyval("ws._g['_front_frame_proof'](%r, 1)" % kind, timeout=180,
                          strict=True)
        settled = board.pyval("ws._g['_front_settle_proof'](%r)" % kind, timeout=60,
                              strict=True)
        live = board.pyval("__import__('moy_play').front_live()", strict=True)
    finally:
        board.leave_cart()
    print("\nFRONT FRAMES %s (%s): %d shown over %d frames in %.0fs, proof %r, "
          "one pixel off %r, settle %r" % (title, kind, s1[0] - s0[0], f1 - f0, seconds,
                                           bad, off, settled))
    assert s1[0] - s0[0] >= (f1 - f0) // 2 > 0, "the front did not show its frames"
    assert c1 == c0, "a frame was written into the game canvas"
    assert bad == 0, "the glass differs from the front's frame: %d bytes" % bad
    assert off > 0, "the proof cannot see a one-pixel shift"
    assert settled, "the settled canvas is not the front's copy"
    assert live, "the proof took the run out of the front"
    return s1[0] - s0[0]


def p4_palette_frames_keep_the_blit(board, title, seconds=2.0):
    """A P4 shows blit565's frames from the cart's memory and leaves blit's
    to the blit (ESP-IDF disables the PPA's palette mode): the run holds a
    CartFrame, yet the palette fixture's frames are written into the game
    canvas frame after frame and no snapshot is taken. The board has no
    frame fold, and says so by absence."""
    assert board.state().get("ffold") is None
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
    assert line is not None and "no cart match" not in line, line
    try:
        st = cart_up(board)
        assert st.get("cart") == title and not st.get("cart_error"), st
        assert board.pyval("ws.run.cart_frame is not None", strict=True) is True
        crc = ("__import__('binascii').crc32(ws.run.canvas._buf)")
        snaps0 = board.pyval("__import__('moy_ppa').snap_stats()", strict=True)
        crc0 = board.pyval(crc, strict=True)
        board.drain(seconds)
        snaps1 = board.pyval("__import__('moy_ppa').snap_stats()", strict=True)
        crc1 = board.pyval(crc, strict=True)
        assert board.pyval("ws.run.cart_frame.fmt", strict=True) == 0
    finally:
        board.leave_cart()
    assert snaps1[:2] == snaps0[:2], "a palette frame was snapshotted"
    assert crc1 != crc0, "the blit did not write the canvas"


def doom_runs_or_opens_the_notice(board, board_dir, floor=None):
    """Doom on a board whose free PSRAM sits near the cart's footprint and
    moves with what the shell holds: the fit check decides, and the board
    does what it said. Where the footprint fits what the board reports free,
    the cart runs, its frames are the host's and it holds `floor`
    (doom_frames_match_the_host); where it does not, launching it opens the
    fit notice -- never an error panel or a crash -- and a compiled cart runs
    after it. Returns ("runs", fps, compared, excluded) or ("notice", notice,
    need, have). The caller has Doom on the store (the `doom` fixture)."""
    need, have = wasm_fit(board, "Doom")
    print("\nDOOM fit: footprint %r, free %r" % (need, have))
    if need[0] <= have[0] and need[1] <= have[1]:
        return ("runs",) + doom_frames_match_the_host(board, board_dir, floor=floor)
    notice = _notice_on_launch(board, "Doom")
    print("\nDOOM fit notice: %r" % notice)
    _runs_clean(board, WASM_CARTS["hello"], check=hello_read_its_greeting)
    return "notice", notice, need, have


NO_MODULE_TITLE = "No Module Wasm"


def wasm_no_module_at_all_runs_on_the_interpreter(board, board_dir):
    """The hello cart with NO compiled module in its folder at all -- just
    main.wasm, as moy-spec's `moy build` leaves it -- plays on the
    interpreter from the launcher, with the short "needs an update" notice,
    on every console board."""
    _wasm_fixture_variant(board, board_dir, _wasm_chip(board_dir),
                          NO_MODULE_TITLE, "nomodule", chips=())
    return _runs_on_interpreter(board, NO_MODULE_TITLE, check=hello_read_its_greeting)


# -- the engine's guards, while the desk is still fresh: the Lua guard in
# particular needs an internal heap the radios have not spent, or its control
# run falls back to PSRAM by itself.


@needs("console", "wasm")
def test_the_hello_module_runs_and_foreign_modules_are_refused(board, wasm):
    wasm_hello_runs_and_foreign_modules_are_refused(board, glass.BOARD_DIR, wasm)


@needs("console", "wasm")
def test_consent_lets_only_a_missing_signature_through(board, wasm):
    wasm_consent_lets_only_a_missing_signature_through(board, wasm)


@needs("console", "wasm")
def test_a_misaligned_load_or_store_of_any_width_is_exact(board, wasm):
    wasm_misaligned_access_is_exact(board, wasm)


@needs("console", "wasm")
def test_a_saturating_float_to_int_conversion_is_exact(board, wasm):
    wasm_saturating_conversions_are_exact(board, wasm)


@needs("console", "wasm")
def test_the_run_stack_works_in_psram_and_internal_sram(board, wasm):
    wasm_run_stack_placements(board, wasm)


@needs("console", "wasm")
def test_terminate_reaches_a_runaway_only_at_its_end(board, wasm):
    wasm_runaway_runs_to_its_end(board, wasm)


@needs("console", "wasm", "lua")
def test_a_lua_cart_after_a_wasm_run_keeps_its_sram(board, wasm):
    wasm_lua_after_wasm_keeps_its_sram(board, wasm)


# -- the Player path (docs/history/wasm_tier_plan_2026-09.md, phase 3): compiled
# carts from the launcher, WiFi off. A floor is the board's (floors/<id>.py);
# a board with none runs the cart and reports its rate.


def _holds(board, title, name, check=None):
    wasm_signing_key()          # a floor is a signed module's rate, run in place
    floor = glass.floor(name)
    if floor is None:
        fps, _samples = wasm_cart_fps(board, title, check=check)
        print("\n%s: %s fps (%s has no %s)" % (title, fps, glass.BOARD, name))
        assert fps > 0, "%s drew nothing" % title
        return
    wasm_cart_holds_its_floor(board, title, floor, check=check)


@needs("console", "wasm")
def test_a_compiled_app_reaches_its_roles_through_imports(board):
    root = wasm_app_push(board, glass.BOARD_DIR)
    try:
        wasm_app_reaches_its_roles(board, root)
    finally:
        remove_carts(board, WASM_APPS)


@needs("console", "wasm")
def test_a_compiled_app_draws_the_toolkits_widgets(board):
    root = wasm_app_push(board, glass.BOARD_DIR)
    try:
        wasm_app_draws_the_toolkit(board, root)
    finally:
        remove_carts(board, WASM_APPS)


@needs("console", "wasm")
def test_the_hello_wasm_cart_holds_its_floor(board, wasm_carts):
    _holds(board, wasm_carts["hello"], "WASM_HELLO_FPS_FLOOR", check=hello_read_its_greeting)


@needs("console", "wasm", "code_area")
def test_an_installed_compiled_cart_runs_in_place_from_the_code_area(board, wasm_carts):
    """The hello cart's signed XIP module goes into an AOT extent at its first
    start and its session runs the text where it lies
    (native/moy_store/code_area.md, section 5): the engine counts a run in
    place, and the extent is filed under the cart's folder."""
    wasm_signing_key()
    if board.pyval("__import__('moy_code').area()", strict=True) is None:
        pytest.skip("this board's store predates the code area (an older image formatted it)")
    before = board.pyval("__import__('moy_wasm').area()", strict=True)
    assert before[0], "sessions run modules from the code area"
    wasm_cart_fps(board, wasm_carts["hello"], check=hello_read_its_greeting)
    after = board.pyval("__import__('moy_wasm').area()", strict=True)
    keys = board.pyval("(lambda c: [e[3] for e in c.entries() if e[2] == c.AOT])"
                       "(__import__('moy_code'))", strict=True)
    assert after[1] > before[1], (before, after)
    assert any(k.startswith("wasm_hello.moy/") for k in keys), keys


@needs("console", "wasm")
def test_a_full_frame_blit_cart_holds_its_floor(board, wasm_carts):
    _holds(board, wasm_carts["blit"], "WASM_BLIT_FPS_FLOOR")


@needs("console", "wasm")
def test_par_items_across_the_cores_match_them_in_order(board, wasm_carts):
    wasm_par_matches_items_in_order(board, lanes=1)


# The two frame formats' way to the glass: on an S3 the fold takes a
# compiled cart's frame straight from its memory (blit's palette, blit565's
# byte swap); on a P4 the PPA scales a blit565 frame from it, and a palette
# frame keeps the blit (ESP-IDF disables the PPA's palette mode).


def _front_kind(board):
    if glass.has("esp32s3"):
        return "fold"
    return "rot" if glass.rotated(board) else "dsi"


@needs("console", "wasm", "esp32s3")
def test_a_palette_frame_goes_to_the_glass_from_the_carts_memory(board, wasm_carts):
    compiled_frames_go_to_the_glass_from_the_cart(board, wasm_carts["blit"], 2)


@needs("console", "wasm", "esp32s3")
def test_a_blit565_frame_goes_to_the_glass_from_the_carts_memory(board):
    jet_push(board, glass.BOARD_DIR)
    compiled_frames_go_to_the_glass_from_the_cart(board, JET_TITLE, 1)


@needs("console", "wasm", "esp32p4")
def test_the_showcases_frames_go_to_the_glass_from_the_cart(board):
    jet_push(board, glass.BOARD_DIR)
    p4_compiled_frames_go_to_the_glass_from_the_cart(
        board, JET_TITLE, glass=not glass.rotated(board))


@needs("console", "wasm", "esp32p4")
def test_a_compiled_carts_palette_frames_are_written_into_the_canvas(board, wasm_carts):
    p4_palette_frames_keep_the_blit(board, wasm_carts["blit"])


@needs("console", "wasm", "esp32s3")
def test_a_compiled_palette_run_shows_its_frames_in_front(board, wasm_carts):
    a_compiled_run_shows_its_frames_in_front(board, wasm_carts["blit"], _front_kind(board))


@needs("console", "wasm")
def test_a_compiled_blit565_run_shows_its_frames_in_front(board):
    jet_push(board, glass.BOARD_DIR)
    a_compiled_run_shows_its_frames_in_front(board, JET_TITLE, _front_kind(board))


@needs("console", "wasm")
def test_a_compiled_cart_with_no_module_runs_on_the_interpreter(board, wasm_carts):
    wasm_no_module_at_all_runs_on_the_interpreter(board, glass.BOARD_DIR)


@needs("console", "wasm")
def test_a_compiled_cart_whose_module_was_tampered_with_is_refused(board, wasm_carts):
    wasm_tampered_module_is_refused(board, glass.BOARD_DIR)


@needs("console", "wasm")
def test_an_unsigned_cart_runs_natively_only_with_native_granted(board, wasm_carts):
    wasm_unsigned_cart_follows_its_consent(board, glass.BOARD_DIR)


@needs("console", "wasm")
def test_a_native_module_moybyte_signed_runs_by_default(board):
    signed_native_runs_by_default(board, glass.BOARD_DIR)


@needs("console", "wasm")
@chaos
def test_a_compiled_cart_too_big_for_the_board_opens_the_notice(board, wasm_carts):
    wasm_too_big_cart_opens_the_notice(board, glass.BOARD_DIR)


@needs("console", "wasm")
def test_a_trap_in_init_is_the_carts_own_error(board, wasm_carts):
    wasm_init_trap_is_the_carts_own_error(board, glass.BOARD_DIR)


@needs("console", "wasm", "vm_stop")
def test_a_trap_in_init_with_the_vm_down_is_the_carts_own_error(board, wasm_carts):
    wasm_init_trap_is_the_carts_own_error(board, glass.BOARD_DIR, stopped=True)


@needs("console", "wasm")
def test_a_cart_whose_imports_the_table_refuses_opens_the_update_notice(board, wasm_carts):
    wasm_refused_imports_keep_the_vm(board, glass.BOARD_DIR)


@needs("console", "wasm", "vm_stop")
def test_a_cart_whose_imports_the_table_refuses_never_stops_the_vm(board, wasm_carts):
    wasm_refused_imports_keep_the_vm(board, glass.BOARD_DIR, stopped=True)


@needs("console", "wasm")
def test_a_folder_in_the_cart_reads_as_a_missing_file(board, wasm_carts):
    wasm_read_of_a_folder_reads_nothing(board, glass.BOARD_DIR)


@needs("console", "wasm")
def test_a_compiled_carts_written_files_outlive_its_session(board, wasm_carts):
    wasm_written_files_outlive_the_session(board, glass.BOARD_DIR)


@needs("console", "wasm")
def test_a_compiled_cart_out_of_native_stack_traps_with_its_numbers(board, wasm_carts):
    wasm_deep_recursion_traps_with_its_numbers(board, glass.BOARD_DIR)


@needs("console", "wasm", "timed_lanes")
@pytest.mark.parametrize("runaway", (False, True))
@pytest.mark.parametrize("tier", ("aot", "interp"))
def test_a_cart_s_timed_lanes_run_and_a_runaway_is_struck(board, lanes_carts, tier, runaway):
    timed_lanes_run(board, tier, runaway)


@needs("console", "wasm")
@pytest.mark.parametrize("which", ("blit", "hello"))
def test_a_compiled_frame_makes_no_crossing(board, wasm_carts, which):
    title = wasm_carts[which]
    a_vm_free_frame_makes_no_crossing(board, title.lower(), title, runtime="wasm",
                                      **_door())


@needs("console", "wasm", "lua")
@pytest.mark.parametrize("runtime", ("lua", "wasm"))
def test_a_frame_that_never_ends_is_ended(board, stuck_carts, runtime):
    a_stuck_run_is_ended(board, runtime)


# -- the showcase, Jet Teapot (ports/jet/README.md): uncapped with WiFi off,
# in Phong, at half and at full width; the floors are the board's.


def _jet(board, name, seconds=10.0, **config):
    wasm_signing_key()          # a floor is a signed module's rate, run in place
    floor = glass.floor(name)
    if floor is None:
        jet_push(board, glass.BOARD_DIR, **config)
        try:
            fps, _ms = jet_fps(board, seconds)
        finally:
            jet_push(board, glass.BOARD_DIR)
        print("\nJet %r: %s fps (%s has no %s)" % (config, fps, glass.BOARD, name))
        assert fps > 0, "Jet drew nothing"
        return
    jet_holds_its_floor(board, glass.BOARD_DIR, floor, seconds, **config)


# The full width is the showcase's number (docs/testing_2026-12.md S4); half
# width is a check that the mode runs, on a short window.
@needs("console", "wasm")
def test_the_jet_showcase_holds_its_floor_at_half_width(board):
    _jet(board, "JET_HALF_FPS_FLOOR", seconds=7.0, width="half", shading="phong")


@needs("console", "wasm")
def test_the_jet_showcase_holds_its_floor_at_full_width(board):
    _jet(board, "JET_FULL_FPS_FLOOR", shading="phong")


# Doom, the published cart (on_glass.published): the fit check
# decides and the board does what it said. Where the board's floors say it
# fits (DOOM_MUST_RUN) it must run, its frames the host's.


@needs("console", "wasm")
def test_doom_runs_or_opens_the_notice(board, wasm_carts, doom):
    got = doom_runs_or_opens_the_notice(board, glass.BOARD_DIR,
                                        floor=glass.floor("DOOM_FPS_FLOOR"))
    if glass.floor("DOOM_MUST_RUN"):
        assert got[0] == "runs", "Doom fits %s every pass, and opened %r" % (
            glass.BOARD, got)


@needs("console")
def test_a_doom_sized_file_is_skipped_when_current_and_sent_when_not(board):
    big_push_skips_when_current_and_sends_when_changed(board, glass.BOARD_DIR)


# -- the shell's compiled commands


@needs("console", "wasm")
def test_wasi_commands_run_in_the_shell(board):
    wasi_commands_run(board, glass.BOARD_DIR)


@needs("console", "wasm")
def test_a_posted_shortfall_is_served_on_the_vms_task(board, stuck_carts):
    a_posted_shortfall_is_served_on_the_vms_task(board, glass.BOARD_DIR)


@needs("console", "elf")
def test_elf_commands_run_in_the_shell(board):
    elf_commands_run(board, glass.BOARD_DIR)


@needs("console", "elf")
def test_a_native_service_starts_and_stops(board):
    native_service_starts_and_stops(board, glass.BOARD_DIR)


@needs("console", "elf")
def test_a_soft_reset_ends_a_native_game(board):
    native_game_ends_with_a_soft_reset(board, glass.BOARD_DIR)


@needs("console", "elf", "esp32p4")
def test_elf_modules_run_isolated_in_u_mode(board):
    elf_umode_isolates(board, glass.BOARD_DIR)


@needs("console", "elf", "esp32p4")
def test_a_game_s_lane_computes_off_the_game_s_core(board):
    """Without the move about every other round's lane is pinned to core 0."""
    cores = elf_lane_cores(board, glass.BOARD_DIR)
    print("\nLANE CORES %s" % cores)
    assert len(cores) >= 12 and set(cores) == {1}, cores


@needs("console", "elf")
def test_what_a_game_writes_as_it_is_stopped_is_whole(board):
    """At the idle priority 160 KB took a P4 more than the stop's two seconds:
    the write was lost, and the game's memory with it until a restart."""
    runs, ended = elf_late_writes(board, glass.BOARD_DIR)
    print("\nLATE WRITE %s, threads killed and processes left %s" % (runs, ended))
    assert runs == [(1, True), (2, True), (3, True)] and ended == (0, 0), (runs, ended)


@needs("console", "elf")
def test_a_frame_s_copy_leaves_the_words_beside_it_alone(board):
    got = elf_frame_edge(board, glass.BOARD_DIR)
    print("\nFRAME EDGE frames %d, wrong beside whole lines %d and shared ones %d, %d thousand rounds, %d of pixels"
          % got)


@needs("console", "elf", "esp32s3")
def test_a_game_s_held_picture_is_shown_from_its_memory(board):
    got = elf_held_frames(board, glass.BOARD_DIR)
    print("\nHELD FRAME pictures %d and %d, none copied" % got)


@needs("console", "elf", "esp32p4")
def test_the_vector_unit_stays_inside_its_module(board):
    elf_vectors(board, glass.BOARD_DIR)


@needs("console", "elf", "esp32p4")
def test_the_chip_turns_15_bit_rows_as_the_module_does(board):
    """moy_rows_convert (native/moy_elf/moy_rows565.h) over tests/fixtures/elf/
    elf_rows.moy: every colour, a PlayStation's sizes, what is refused, and
    that it gives back what it took."""
    import tempfile
    from tools import elf_cart
    chip = _wasm_chip(glass.BOARD_DIR)
    if not elf_cart.available(chip):
        pytest.skip("no %s toolchain under ~/.espressif for the native modules" % chip)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    out = os.path.join(tempfile.mkdtemp(prefix="moy_elf_"), "elf_rows.moy")
    elf_cart.build(str(ROOT / "tests" / "fixtures" / "elf" / "elf_rows.moy"), out, [chip], signed=key_named())
    _push_folder(board, glass.BOARD_DIR, out, root + "/elf_rows.moy")
    board.pyval(RESCAN, timeout=60)
    for _ in range(2):
        st, got = _sh(board, "elf.rows/rows", timeout=60)
        print("\n" + "\n".join(got))
        assert st == 0 and got[-1] == "rows right" and len(got) == 21, (st, got)


@needs("console", "elf", "esp32p4")
def test_a_module_maps_what_is_free_in_pieces(board):
    elf_maps_out_of_pieces(board, glass.BOARD_DIR)


@pytest.mark.parametrize("under", ["run", "radios"])
@needs("console", "speaker")
def test_the_speaker_leaves_the_free_space_whole(board, under):
    """The speaker's memory is made at the boot, and a compiled cart's stream
    swaps its ring for a short one and back (native/moy_audio/moy_aud_out.c,
    MADE AT THE BOOT and chan_swap). The first sound under 40 KB taken of
    the internal heap, as a compiled run holds its own, or under both radios;
    then a stream with the same coming inside it and staying past its end:
    after each, what came given back, the largest free block is the boot's."""
    from on_glass import _ble, rest_holders, station_up
    if under == "radios" and not (glass.has("ble") and glass.has("net")):
        pytest.skip("no radios of its own to bring up")
    aud = "__import__('moy_audio')."
    val = lambda expr, secs=20: board.pyval(expr, timeout=secs, strict=True)
    heap = ("(lambda r: (sum(x[1] for x in r), max(x[2] for x in r)))"
            "(__import__('esp32').idf_heap_info(0x808))")
    hold = "__import__('moy_play').sram_hold(%d)"
    ble = _ble(board)

    def come():
        if under == "run":
            held = val(hold % 40960)
            assert held >= 40960, held
            return
        assert val("%s.start()" % ble, 30) is True, "Bluetooth did not start"
        board.pyexec("ws.spine.wifi_hold('dev')", timeout=20, strict=True)
        board.drain(3.0)
        assert station_up(board) is True, "Wi-Fi did not start"

    def go():
        if under == "run":
            board.pyval(hold % 0, timeout=20)
            board.drain(1.0)
            return
        board.pyexec("ws.spine.wifi_release('dev')", timeout=20)
        if not was_ble:
            board.pyval("%s.stop()" % ble, timeout=30)
        board.drain(6.0)

    glass.reboot(board)
    if under == "radios" and rest_holders(board):
        pytest.skip("the SSH server holds the radio")
    was_ble = under == "radios" and val("bool(getattr(%s, 'available', False))" % ble)
    asleep = val(aud + "out()")[0] == 0     # a console at volume 0 heard no chime
    free, big = val(heap)
    try:
        come()
        assert val(aud + "start()")[0] == 1
    finally:
        go()
    free1, big1 = val(heap)
    s = val(aud + "snd_open(512)")
    assert s > 0, "no stream"
    try:
        snd_plays(board, s)
        board.drain(0.6)                    # the feeder swaps between blocks
        try:
            come()
            val(aud + "snd_close(%d)" % s)
            board.drain(0.8)
        finally:
            go()
    finally:
        board.pyval(aud + "snd_close(%d)" % s, timeout=20)
    assert val(aud + "out()")[0] == 1, "the long ring did not come back"
    free2, big2 = val(heap)
    print("SPEAKER %s, %s: free %d, first sound %d, stream %d; largest %d, %d, %d"
          % (under, "asleep" if asleep else "up", free, free1, free2, big, big1, big2))
    # ESP-IDF's figure is rounded down to its size class: 4 KB here.
    assert big - min(big1, big2) <= 4096, (free, free1, free2, big, big1, big2)


@needs("console", "elf", "esp32p4")
def test_ordinary_use_leaves_psram_whole(board):
    ordinary_use_leaves_psram_whole(board)


@needs("console", "caches")
def test_psrams_low_mark_reads_a_shortage(board):
    psrams_low_mark_reads_a_shortage(board)


@needs("console", "elf")
def test_a_module_makes_code_and_runs_it(board):
    elf_makes_code(board, glass.BOARD_DIR)


@needs("console", "elf", "esp32p4")
def test_a_module_publishes_code_it_wrote(board):
    elf_publishes_code(board, glass.BOARD_DIR)


@needs("console", "elf", "esp32p4")
def test_a_signed_module_runs_in_place_from_the_code_area(board):
    elf_runs_in_place(board, glass.BOARD_DIR)


@needs("console", "elf", "esp32s3")
def test_a_big_s3_module_runs_in_place_from_the_code_area(board):
    elf_runs_in_place_s3(board, glass.BOARD_DIR)


# -- a frame overwritten right after its present -----------------------------
#
# tests/fixtures/wasm/scribble.moy's native module: each frame one green, the
# buffer it was blitted from filled with another colour the moment the
# present returns. The front shows the frame it was handed: the game's
# picture on the buffer the last frame drew into is one colour, a green.
# With cfg("sized") the frames are 240x160, or 512x240 (WIDE: more pixels than
# the screen, whose copy the front asks the console for as the first comes),
# by the OS row moy_present_size, in
# the screen's rows 13 to 226: where the board scales such a frame itself
# (`front_stats`' layout 3, a DSI board keeping three buffers and the rotated
# one) the picture is the PPA's, each way the largest sixteenth that fits
# those rows, centred, and the game's box around it is black on EVERY buffer, also after a notice, the task manager and the
# pause drew over it from the canvas. A rotated board's buffers are read
# turned, each landscape row a column of the panel's.

SCRIBBLE_TITLE = "Scribble"
SIZED, WIDE = 1, 3                      # the fixture's cfg("sized")

_SCRIBBLE_PROOF = """
def _scribble_size(sized):
    return (512, 240) if sized == 3 else (240, 160)

def _scribble_proof(sized, every):
    import moy_glass, moy_ppa
    comp = ws.comp
    ox, oy, scale = _ff_rect()
    moy_ppa.sync()
    fbw, fbh = comp.size()
    s16 = int(scale * 16)       # moy_sized_place's arithmetic
    bw, bh, top, rh = 20 * s16, 15 * s16, 13 * s16 // 16, 213 * s16 // 16
    x0, y0, ow, oh = ox, oy, bw, bh
    pw = getattr(comp, '_pw', None)
    if sized and moy_glass.front_stats()[2] == 3:
        fw, fh = ws._g['_scribble_size'](sized)
        sx, sy = 320 * s16 // fw, 213 * s16 // fh
        ow, oh = fw * sx // 16, fh * sy // 16
        x0, y0 = ox + (bw - ow) // 2, oy + top + (rh - oh) // 2
    elif sized:
        y0, oh = oy + top, rh
    if pw:                      # the box and the picture as the panel has them
        turn = lambda x, y, w, h: ((y, fbw - x - w, h, w) if comp.angle == 90
                                   else (fbh - y - h, x, h, w))
        ox, oy, bw, bh = turn(ox, oy, bw, bh)
        x0, y0, ow, oh = turn(x0, y0, ow, oh)
        fbw = pw
    n = len(comp._fbs)
    out = []
    for k in (range(n) if every else (comp._front if pw else (comp._back - 1) % n,)):
        fb = memoryview(comp._fbs[k])
        a = 2 * (y0 * fbw + x0)
        word = bytes(fb[a:a + 2])
        row, black = word * ow, bytes(2 * bw)
        bad = 0
        for y in range(oy, oy + bh):
            a = 2 * (y * fbw + ox)
            if y < y0 or y >= y0 + oh:
                bad += fb[a:a + 2 * bw] != black
            else:
                p = a + 2 * (x0 - ox)
                bad += (fb[p:p + 2 * ow] != row or fb[a:p] != black[:p - a]
                        or fb[p + 2 * ow:a + 2 * bw] != black[:a + 2 * bw - p - 2 * ow])
        out.append((word[0] | word[1] << 8, bad))
    return out

def _scribble_rows(sized):
    import moy_evq
    _, _, scale = _ff_rect()
    px = moy_evq.screen_pixels(ws.run.player.lua.pid)
    lit = [y for y in range(240) if any(px[640 * y:640 * y + 640])]
    s16 = int(scale * 16)
    fh = ws._g['_scribble_size'](sized)[1]
    h = fh * (213 * s16 // fh) // 16
    y0 = 13 * s16 // 16 + (213 * s16 // 16 - h) // 2
    near = lambda v: (v * 16 + s16 // 2) // s16
    return (lit[0], lit[-1] + 1), (near(y0), near(y0 + h))
"""

_GREENS = frozenset(k << 5 for k in range(1, 63))


def _scribble_push(board, board_dir, sized):
    """The fixture built for this board's chip, its native module on (a P4
    confines it, so it runs signed or not), pushed as scribble.moy with cfg("sized") `sized`."""
    import tempfile
    from tools import elf_cart, wasm_cart
    chip = _wasm_chip(board_dir)
    out = os.path.join(tempfile.mkdtemp(prefix="moy_scribble_"), "scribble.moy")
    wasm_cart.build(str(ROOT / "tests" / "fixtures" / "wasm" / "scribble.moy"), out, chips=())
    elf_cart.build(out, out, [chip], signed=key_named())
    path = os.path.join(out, "manifest.json")
    with open(path) as f:
        man = json.load(f)
    man["moybyte"]["config"]["sized"] = sized
    with open(path, "w") as f:
        json.dump(man, f)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    _push_one_shot(board, board_dir, out, root.rstrip("/") + "/scribble.moy")
    board.pyval(RESCAN, timeout=60)


def _scribble_in_front(board, sized):
    """The run is in the kernel's front to stay: a WIDE one gives it back for
    a few of the console's frames, once, as its first frame asks for room."""
    live = "__import__('moy_play').front_live()"
    for settle in (0.0, 1.0) if sized == WIDE else (0.0,):
        board.drain(settle)
        end = time.monotonic() + 5.0
        while not board.pyval(live, strict=True):
            assert time.monotonic() < end, "the run did not take the front: %r" % (board.state(),)
            board.drain(0.2)


def _scribble_whole(board, sized, every, what):
    got = board.pyval("ws._g['_scribble_proof'](%r, %r)" % (sized, every), timeout=120,
                      strict=True)
    for colour, bad in got:
        assert bad == 0 and colour in _GREENS, (
            "%s: a buffer's game box is not one whole frame (colour %#06x, %d rows off): %r"
            % (what, colour, bad, got))
    return [c for c, _ in got]


def a_frame_overwritten_after_its_present_is_shown_whole(board, board_dir, sized):
    """Run the fixture in front and read the glass: whole frames while it
    plays, and on every buffer once a notice has come and gone over it and
    once the task manager has; its end mid-frame gives the console back.
    Returns the colours seen and the layout the front kept its copy in."""
    _scribble_push(board, board_dir, sized)
    line = board.cmd("run %s" % SCRIBBLE_TITLE.lower(), wait_for="REMOTE run", timeout=60)
    assert line is not None and "no cart match" not in line, line
    seen = []
    try:
        _scribble_in_front(board, sized)
        assert board.pyval("type(ws.run.player.lua).__name__", strict=True) == "ElfGame"
        assert board.pyexec(_FRONT_FRAME_PROOF, strict=True)
        assert board.pyexec(_SCRIBBLE_PROOF, strict=True)
        _quiet_from(board)
        for _ in range(12):
            board.drain(0.25)
            seen += _scribble_whole(board, sized, False, "playing")
        fmt = board.pyval("__import__('moy_glass').front_stats()[2]", strict=True)
        assert len(set(seen)) > 3, "the frames did not change: %r" % (seen,)
        # a notice over the game is drawn from the canvas; the frames after
        # it own the whole box again, on every buffer
        assert board.pyexec("ws.notices.notice('Bench', 'over the game', 'ok', 1200)"), board.last_error
        board.drain(0.6)
        _quiet_from(board)
        board.drain(0.6)
        _scribble_whole(board, sized, True, "after a notice")
        # Super: the task manager over the game, then the game again
        src = "ws.input.source('local')"
        assert board.pyexec("%s.set_button('start', True)" % src), board.last_error
        try:
            end = time.monotonic() + 6.0
            while "tasks" not in (board.state(keys=("stack",)).get("stack") or ()):
                assert time.monotonic() < end, "the task manager never opened"
                board.drain(0.3)
            if sized and fmt == 3:      # the console's picture is where the glass had it
                rows, want = board.pyval("ws._g['_scribble_rows'](%d)" % sized, timeout=60, strict=True)
                assert rows == want, "the slot's copy lies in other rows than the glass's picture"
        finally:
            assert board.pyexec("%s.set_button('start', False)" % src), board.last_error
        assert board.pyexec("ws.close_tasks()"), board.last_error
        end = time.time() + 5.0
        while not board.pyval("__import__('moy_play').front_live()", strict=True) \
                and time.time() < end:
            board.drain(0.2)
        assert board.pyval("__import__('moy_play').front_live()", strict=True), \
            "the game did not take the front again after the task manager"
        board.drain(0.6)
        _scribble_whole(board, sized, True, "after the task manager")
        # its end with a frame in flight
        assert board.cmd("end", wait_for="REMOTE", timeout=20.0) == "REMOTE end"
        end = time.monotonic() + 30.0
        while True:
            st = board.state(keys=("front", "stack"))
            if st and not st.get("front") and st.get("stack"):
                break
            assert time.monotonic() < end, "the console did not come back from its end"
            board.drain(0.5)
    finally:
        board.leave_cart()
    print("\nSCRIBBLE sized=%r: %d whole frames read, %d colours, layout %r"
          % (sized, len(seen), len(set(seen)), fmt))
    return seen, fmt


@needs("console", "wasm", "esp32p4")
def test_a_frame_overwritten_after_its_present_is_shown_whole(board):
    if glass.rotated(board):
        pytest.skip("the proof reads a DSI compositor's buffers")
    a_frame_overwritten_after_its_present_is_shown_whole(board, glass.BOARD_DIR, 0)


@needs("console", "wasm", "esp32p4")
@pytest.mark.parametrize("sized", (SIZED, WIDE))
def test_a_sized_frame_overwritten_after_its_present_is_shown_whole(board, sized):
    _, fmt = a_frame_overwritten_after_its_present_is_shown_whole(board, glass.BOARD_DIR, sized)
    if board.pyval("len(ws.comp._fbs)", strict=True) >= 3:
        assert fmt == 3, "the board did not scale the sized frame itself"


# -- the console over a native game ------------------------------------------
#
# What the console draws over a native game is read off the buffer the panel
# took last (`tools/board.py shot`'s, `_front` where the compositor names it):
# the card stands in it whole, the wash lies over the game beside it, and once
# the game plays on, its box is one whole frame again and the glass around it
# is, on every buffer the front scans, the glass it had.

_OVER_PROOF = """
def _over_buf():
    comp = ws.comp
    fbs = comp._fbs
    i = getattr(comp, '_front', None)
    if i is None:
        i = (comp._back - 1 - len(getattr(comp, '_pend3', None) or ())) % len(fbs)
    return memoryview(fbs[i])

def _over_rect(x, y, w, h):
    comp = ws.comp
    pw = getattr(comp, '_pw', None)
    if not pw:
        return comp._w, comp._h, x, y, w, h
    if comp.angle == 90:
        return pw, comp._ph, y, comp._ph - x - w, h, w
    return pw, comp._ph, pw - y - h, x, h, w

def _over_words(x, y, w, h, step):
    # {word: count} of a rect of the glass, every `step`-th pixel both ways
    import moy_ppa
    moy_ppa.sync()
    fb = _over_buf()
    W, H, x, y, w, h = _over_rect(x, y, w, h)
    out = {}
    for r in range(y, y + h, step):
        for c in range(x, x + w, step):
            a = 2 * (r * W + c)
            v = fb[a] | fb[a + 1] << 8
            out[v] = out.get(v, 0) + 1
    return out

def _over_rim(x, y, w, h):
    # the checksum of the glass around a rect of it
    import binascii
    fb = _over_buf()
    W, H, x, y, w, h = _over_rect(x, y, w, h)
    k = binascii.crc32(fb[:2 * y * W])
    k = binascii.crc32(fb[2 * (y + h) * W:2 * W * H], k)
    for r in range(y, y + h):
        a = 2 * r * W
        k = binascii.crc32(fb[a:a + 2 * x], k)
        k = binascii.crc32(fb[a + 2 * (x + w):a + 2 * W], k)
    return k
"""

def _over(board, call, *args):
    return board.pyval("ws._g['_over_%s'](%s)" % (call, ", ".join(map(str, args))),
                       timeout=60, strict=True)


def _until(board, expr, what, most=10.0):
    end = time.monotonic() + most
    while not board.pyval(expr, strict=True):
        assert time.monotonic() < end, "%s: %r" % (what, board.state())
        board.drain(0.2)


def _game_box(board):
    """The game's rect on the glass, (x, y, w, h)."""
    ox, oy, scale = board.pyval("ws._g['_ff_rect']()", strict=True)
    return ox, oy, int(320 * scale), int(240 * scale)


def _game_colours(board, box, right):
    """The words in the game's picture, a band left of `right` clear of the
    black a sized frame has around it."""
    x, y, w, h = box
    x0 = x + w // 10
    assert right - x0 > 40, (box, right)
    return _over(board, "words", x0, y + h // 4, right - 8 - x0, h // 2, 8)


def _pause_card_is_on_the_glass(board, box, what):
    """The open pause card on the buffer the panel took: its face fills
    most of its rect, and the held game beside it is washed."""
    _until(board, "ws.pause.open and ws.pause.card_rect() is not None",
           "%s: the pause card never opened" % what)
    board.drain(1.0)
    x, y, w, h = card = board.pyval("ws.pause.card_rect()", strict=True)
    face = board.pyval("ws.sys_canvas._col(ws.theme_colors['surface'])", strict=True)
    words = _over(board, "words", x + w // 8, y + h // 8, 3 * w // 4, 3 * h // 4, 6)
    assert words.get(face, 0) > sum(words.values()) // 2, (
        "%s: the pause card is open and not on the glass: %d of the %d pixels read in its "
        "rect %r are its face's %#06x, the most %r"
        % (what, words.get(face, 0), sum(words.values()), card, face,
           sorted(words.items(), key=lambda kv: -kv[1])[:4]))
    held = board.pyval("(lambda v: v and v[2 * 320 * 120 + 320] | v[2 * 320 * 120 + 321] << 8)"
                       "(ws.run.cart_frame.take())", strict=True)
    if x - box[0] - box[2] // 10 <= 40:
        return                           # a small window, under the card whole
    beside = _game_colours(board, box, x)
    assert len(beside) == 1 and held in _GREENS, (what, held, beside)
    if held > 8 << 5:                    # a green a wash can be told on
        assert max(beside) < held, "%s: the game beside the card is not washed" % what


def _plays_on(board, box, what):
    """The game alone on the glass: whole frames of its own greens, moving."""
    greens = []
    for _ in range(8):
        words = _game_colours(board, box, box[0] + box[2] - box[2] // 10)
        assert len(words) == 1 and set(words) <= _GREENS, "%s: %r" % (what, words)
        greens += words
        board.drain(0.1)
    assert len(set(greens)) > 2, "%s: the game does not move: %r" % (what, greens)


def the_pause_card_shows_over_a_native_game(board, board_dir, sized):
    """Scribble paused full screen by the console's key, and in a desk
    window by the touch pad's pause where the pad shows: the card is on the
    panel's picture each time, and Resume gives the game back whole, the
    glass around it (the touch pad) as it was."""
    _scribble_push(board, board_dir, sized)
    line = board.cmd("run %s" % SCRIBBLE_TITLE.lower(), wait_for="REMOTE run", timeout=60)
    assert line is not None and "no cart match" not in line, line
    front = "__import__('moy_play').front_live()"
    src = "ws.input.source('local')"

    def press(k):
        # far under START_HOLD_MS (console_input.py), from which on `start` is
        # the task manager's: on the board a drain of 0.3 s and the two lines'
        # way lasted 330 to 442 ms, and longer from a busy PC
        assert board.pyexec("%s.set_button(%r, True)" % (src, k)), board.last_error
        board.drain(0.1)
        assert board.pyexec("%s.set_button(%r, False)" % (src, k)), board.last_error

    try:
        _scribble_in_front(board, sized)
        assert board.pyexec(_FRONT_FRAME_PROOF, strict=True)
        assert board.pyexec(_OVER_PROOF, strict=True)
        _quiet_from(board)
        board.drain(0.5)
        box = _game_box(board)
        rim = _over(board, "rim", *box)
        # Super again, Resume, Back
        for k in ("a",) if sized else ("start", "a", "b"):
            what = "full screen, resumed by %r" % k
            press("start")
            _pause_card_is_on_the_glass(board, box, what)
            press(k)
            _until(board, "not ws.pause.open and " + front, what + ": it did not resume")
            _quiet_from(board)
            board.drain(0.4)
            _plays_on(board, box, what)
            for _ in range(6):                  # whichever buffer the front shows
                assert _over(board, "rim", *box) == rim, (
                    "%s: the glass around the game is not what it was" % what)
                board.drain(0.1)
        press("start")
        _until(board, "ws.pause.open", "the pause card never opened")
        assert board.pyexec("ws.pause.choose(ws.pause.rows.index(ws.pause.WINDOW))"), \
            board.last_error
        board.drain(1.0)
        _quiet_from(board)
        box = _game_box(board)
        _plays_on(board, box, "in a window")
        at = board.pyval("ws.tpad.pause if ws.tpad.shows() else None", strict=True)
        if at is not None:
            board.tap(at[0] + at[2] // 2, at[1] + at[2] // 2)
        else:
            assert board.pyexec("ws.pause.show()"), board.last_error
        _pause_card_is_on_the_glass(board, box, "in a window")
        press("b")
        _until(board, "not ws.pause.open", "in a window: it did not resume")
        board.drain(0.5)
        _plays_on(board, box, "in a window, resumed")
    finally:
        board.pyexec("ws.pause.open and ws.pause.close()")
        board.leave_cart()


@needs("console", "wasm", "esp32p4")
@pytest.mark.parametrize("sized", (0, SIZED, WIDE))
def test_the_pause_card_shows_over_a_native_game(board, sized):
    the_pause_card_shows_over_a_native_game(board, glass.BOARD_DIR, sized)


_TWO_GAMES = (("Two Games Back", 1), ("Two Games Front", 8))


def _two_games_push(board, board_dir):
    """Two Python games whose picture is one colour, the next every frame:
    the back's of palette 1..6, the front's of 8..13."""
    import tempfile
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    for title, first in _TWO_GAMES:
        name = title.lower().replace(" ", "_")
        out = os.path.join(tempfile.mkdtemp(prefix="moy_two_"), name + ".moy")
        os.makedirs(out)
        with open(os.path.join(out, "manifest.json"), "w") as f:
            json.dump({"format": "moy-1", "version": 1, "title": title, "id": "test." + name,
                       "fps": "free", "runtime": "python", "main": "main.py",
                       "canvas": "320x240", "moybyte": {"type": "game",
                                                        "permissions": ["graphics"]}}, f)
        with open(os.path.join(out, "main.py"), "w") as f:
            f.write("n = 0\n\ndef _draw():\n    global n\n    n += 1\n"
                    "    cls(%d + n %% 6)\n" % first)
        _push_folder(board, board_dir, out, root + "/" + name + ".moy")
    board.pyval(RESCAN, timeout=60)


def two_games_both_show(board, board_dir):
    """Two games in desk windows, side by side and one over the other: each
    one's picture is on the panel's buffer and moves, the back's where the
    front leaves it. Returns {placing: (the front's draws a second, the back's)}."""
    _two_games_push(board, board_dir)
    rates = {}
    fps_was = board.pyval("bool(ws.show_fps)", strict=True)
    board.pyexec("ws.show_fps = False", strict=True)       # its chip is drawn in the game
    try:
        for title, _ in _TWO_GAMES:
            assert board.pyexec("ws.open([c for c in ws.carts.all if c['title'] == %r][0])"
                                % title), board.last_error
            _until(board, "ws.cart and ws.cart.get('title') == %r" % title,
                   title + " did not open")
            board.drain(1.0)
            assert board.pyexec("w = ws.wm.windows['desktop']\n"
                                "if w.saved is not None: ws.wm.toggle_max(w)"), board.last_error
        assert board.pyval("len(ws.procs.list)", strict=True) == 1, "the first game closed"
        assert board.pyexec(_OVER_PROOF, strict=True)
        _quiet_from(board)
        W, H = board.pyval("(ws.sys_canvas.w, ws.sys_canvas.h)", strict=True)
        x, y, w, h = W // 32, H // 8, 7 * W // 16, 11 * H // 20
        for what, fx, fy in (("side by side", W // 2, y),
                             ("overlapping", x + W // 5, y + H // 8),
                             ("apart again", W // 2, y)):
            assert board.pyexec(
                "for k, v in ws.wm.windows.items():\n"
                "    if v.kind == 'desktop':\n"
                "        v.w, v.h = %d, %d\n"
                "        v.x, v.y = (%d, %d) if k == 'desktop' else (%d, %d)\n"
                "ws.wm._win_sig = None\n"
                "ws.mark_dirty()" % (w, h, fx, fy, x, y)), board.last_error
            board.drain(1.5)
            boxes = board.pyval("[tuple(map(int, ws.wm._game_rect(v))) for v in "
                                "(ws.wm.windows[ws.procs.list[0].key], ws.wm.windows['desktop'])]",
                                strict=True)
            seen = [set(), set()]
            for r in range(12):
                for i, (bx, by, bw, bh) in enumerate(boxes):
                    if i == 0 and fx < bx + bw:
                        bw = fx - 8 - bx                   # what the front leaves of it
                    words = _over(board, "words", bx + 8, by + 8, bw - 16, bh - 16, 8)
                    assert len(words) == 1, "%s: %s's picture is not one colour: %r" % (
                        what, _TWO_GAMES[i][0], words)
                    seen[i].update(words)
                # Out of step with the colours: a pause that varies, where
                # `drain` ends on a whole serial read of 0.2 s and the draws
                # from look to look can all be a multiple of three.
                time.sleep(0.1 + 0.02 * r)
            assert not seen[0] & seen[1] and min(map(len, seen)) > 2, (
                "%s: a game's picture does not move on the glass, or is the other's: %r"
                % (what, seen))
            at = ("(__import__('time').ticks_ms(), ws.run.player.ns['n'], "
                  "ws.procs.list[0].run.player.ns['n'])")
            a = board.pyval(at, strict=True)
            board.drain(4.0)
            b = board.pyval(at, strict=True)
            rates[what] = tuple((q - p) * 1000 / (b[0] - a[0]) for p, q in zip(a[1:], b[1:]))
    finally:
        board.leave_cart()
        board.pyexec("[ws.procs.close(p) for p in list(ws.procs.list)]")
        board.pyexec("ws.show_fps = %r" % fps_was)
    return rates


@needs("console", "esp32p4")
def test_two_game_windows_both_show(board):
    two_games_both_show(board, glass.BOARD_DIR)
