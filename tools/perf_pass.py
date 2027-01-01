#!/usr/bin/env python3
# Map (grep -n a name to jump there):
#   -- the record           metric, record, history_path, append, history, previous
#   -- the protocol         protocol, protocol_key, same_protocol, protocol_name, infer_protocol
#   -- the comparison       band, compare, block
#   -- the gate             accept_record, baseline, gate_band, verdict, gate, sram_moves
#   -- the measurement      measure (the boot animation, desk idle, heap, SRAM by part, code area, owners, ledger, the cycle, window drag, modal open, the tree pages, the roster, the compiled cart)
#   Stage                   one board's phases, their metrics and errors
#   -- the command line     main (`tools/board.py perf-baseline`)
"""A board's perf measurement: its phases, the record, the band and the gate.

    tools/board.py perf-baseline tdeck --image COMMIT
                                               measure the board as it is
                                               (`fresh`: just booted), record
                                               it, print the block

The board pass measures inside each board's suite: tests/glass/perf.py runs
these phases as checks (the start probe first thing after the boot, the
roster, the drift of the end from the start) and the boot animation of the
boot the pass gave it (tests/glass/test_perf.py), and writes their record under
the `pass` protocol. `perf-baseline` is the same phases by hand, on a board
as it is; its `fresh` records enter no ledger and no gate.

WHAT IT MEASURES, with the meters the `perf` skill names and nothing new,
every phase with the FPS chip off, SHOW FPS's default, under PERF DIAG as
without it (`p4_perf.set_diag`: the `diag` word switches the chip with it,
and a P4's suite runs under the diag):

    boot animation  the figures the kernel kept of the boot animation the
                    board's boot played (moy_kernel.boot_play, the dev
                    channel's start `anim`; the `KERNEL boot play` line):
                    its frame rate over the moving part (frames over
                    MOY_BOOT_ANIM_STILL_MS), the frame slots it dropped, the
                    longest gap between two frames and the longest and mean
                    draw of a frame (BOOT_ANIM_SPEC). Read only at a boot (the
                    kernel's start `boot`: no VM start since), each None
                    where no animation played (no panel, Settings' switch
                    off)
    desk idle       drawn fps off the kernel loop's drawn-frame counter
                    (`pump.drawn`, PERF DIAG off) and the collector's stops
                    from `gc.pauses()` over the same windows, which start
                    from a collection: the reads allocate (about 450 bytes
                    each), and the garbage the stage and the suite left would
                    otherwise put the collection they tip into the window
                    one run in a few; then, under
                    PERF DIAG, the mean work of a loop frame from the
                    kernel's LOOP line (`ms=`, the pacing sleep left out),
                    because an idle desk may draw no frame at all
    heap            the HEAPCAPS line at the idle desk: internal SRAM free, its
                    largest block and its low-water, PSRAM free, its largest
                    block and its low-water, the gc heap held and live
    code area       the CODE line (dev_channel.code_line, moy_code.stats):
                    the area's size, its live extents' sectors, the sectors
                    no extent holds, those run since the reset, and the live
                    ones by kind; each None where the store has no area
    owners          the OWNERS line (dev_channel.owners_line): the Lua
                    heap's internal and PSRAM bytes (moycore.alloc_stats),
                    the app services' Lua states' (moycore.svc_budget), the
                    buffers the ledger's BUFS rows hold and the PSRAM each
                    other kind of the ledger's rows holds (PSRAM_KINDS,
                    information at the idle desk), with the most its UI
                    kind held since the boot (`psram ui high`, recorded at
                    the session's end too), each None where the build lacks
                    the meter
    the region      the kernel's small-block pool (moy_kernel.kpool()): its
                    size, the bytes in use at its high water and the blocks
                    it could not take since the boot, None where the board
                    keeps no pool; the PSRAM census by call site outside
                    it (moy_kernel.kalloc_sites, named from the board's
                    built image), information whose growth across the
                    session is the residue; and THE MARK's alive RUN, BRIEF
                    and BOARD blocks made after the start (kalloc_late),
                    of which none that ends may outlive the session's runs
                    (native/moy_kernel/memory_lifetimes_2026-12.md, THE GUARDS)
    ledger          the LEDGER line (dev_channel.ledger_line): the PSRAM
                    ledger's refusals, cache refusals, drops and strays
                    since the boot, each gated LOWER, and the gc's growth
                    stall and its longest as information (LEDGER_SPEC);
                    None where the build lacks the meter
    the cycle       one cart per runtime (CYCLE_CARTS) opened and closed
                    CYCLES times after one that warms it, every memory (the
                    heaps with their low-waters, internal SRAM by part, the
                    owners and PSRAM by kind, the code area by kind) read at
                    the idle desk after the warm open and after each; each
                    figure's leak (its last read less the best) is a
                    `leak <runtime> ` metric, held to tools/perf_drift.py's
                    CYCLE (a leak past its floor fails the check) and, as any
                    metric, to the board's history; a runtime the board
                    lacks reads None
    SRAM by part    the SRAM line (runtime/boot/dev_channel.py, sram_parts):
                    the internal SRAM the radio, USB, audio, the display, the
                    VM, the kernel and the system hold, and the heap's used
                    bytes no part names; a part the board lacks is absent.
                    `sram kalloc`, what our own allocator holds, is in none
                    of them: information, its sites `tools/board.py BOARD
                    sram`'s to name
    window drag     on a windowed tier, the dev channel's `drag` (the top
                    window's title strip oscillated, a window opened for it
                    when none is) under PERF DIAG: drawn fps and frame ms
    tree pages      the UI tree's targets (#352): Settings opened over the
                    idle desk TREE_OPENS times, the median ms of its first
                    frame; a press on its Time zone row, the ms from the
                    frame that takes it to the end of the frame that first
                    shows that page; Mixed Rows, a settings page's rows in a
                    test app (pushed and removed), dragged and coasting
                    TREE_SCROLLS times, the median ms of their painted
                    frames, and where there are windows its window, of
                    MIXED_WINDOW, dragged as Settings' is; Settings' LONG_PAGE
                    scrolled as Mixed Rows is, a page as a person has it;
                    Long List's thousand rows scrolled once, their
                    frames' median ms and the handler runs the scroll made
    modal open      the system menu opened over the idle desk MODAL_OPENS
                    times: the median ms of the frame that first draws it
                    (its caches made and its page painted whole), and of
                    the frame that first draws the desk back once it closes
    the roster      `tools/p4_perf.py`'s DEFAULT_ROSTER, the carts #66 tracks
                    on every console board: each run from the launcher, its
                    drawn fps as `p4_perf.measure` takes it (PERF DIAG off,
                    the shipping number the ledger records), then PERF DIAG
                    switched on in the same run for its frame ms: LOOP's mean loop
                    frame work times PERF's loop frames per drawn frame, the
                    work behind one frame on the glass (a paced cart's
                    tick-only frames included), absent where the loop spins
                    between frames (a run in the kernel's front). A test
                    fixture of the roster (Brick Siege Lua), which no image
                    carries, is pushed from system_carts/ for the run and
                    removed after it. A title that is not a run tile on the
                    board's home is not run: `run` would start the first tile
                    holding the name
    compiled cart   Jet Teapot (`tools/jet_cart.py`), built for the board's
                    chip, pushed, run uncapped as the suites' floor runs it,
                    measured as a roster cart and removed again; absent (with
                    the reason) when the OTA signing key is not on this
                    machine. Where the SDK builds its native module
                    (NATIVE_CHIPS), the cart built with it too is pushed over
                    it and measured on that module ("Jet Teapot native
                    uncapped")
    PICO-8 bench    where the board runs Lua carts, the carts of
                    tools/p8_bench.py's BENCH this machine's corpus holds:
                    each imported with its driver, pushed, run uncapped,
                    measured as a roster cart once its scripted scenario has
                    reached play (p8_bench.label: `p8 <lid> fps`, `p8 <lid>
                    frame`) and removed; a cart the corpus lacks is ABSENT, its metrics
                    None and information only (the condition `p8_absent`)
    Retro bench     where the board runs native modules, one homebrew ROM a
                    system of tools/retro_bench.py's BENCH: Retro pushed
                    with that system's module, the ROM opened with it as
                    Files opens one, measured as a roster cart on the native
                    tier (`retro <system> fps`, `retro <system> frame`) and
                    taken off; a system this checkout lacks a module or a
                    ROM for is ABSENT (the condition `retro_absent`), and
                    what the idle desk holds after the bench against before
                    is the condition `retro_memory`

and leaves the board as it found it: no cart, diag, uncap and the FPS chip as
they were, the window it opened closed, the carts it pushed gone.

THE RECORD. One JSON object a run (`record`): the board, the date, the commit
the image was built from, the image (its stamp, sha256 and whether this pass
flashed it), the tree that measured, how long the stage took, the conditions
(WiFi holders), the protocol and each metric's value, unit, sample count and
samples. It is
appended to `~/.cache/moybyte-perf/<board>.jsonl` (MOYBYTE_PERF_DIR moves the
directory), a metric that is the last record's to the digit by its name alone
(`same`, which `history` fills in), outside the repo because the numbers are this machine's boards',
and written to `--out`, the pass's log dir.

THE PROTOCOL. How the board got to its measurement, because a board measures
differently after a suite than after a boot (internal SRAM, and the carts
behind a cart run earlier in the same boot, #249): `pass` is the suite's own
(docs/testing_2026-12.md section 5), `fresh` is `perf-baseline`'s, the board
booted and nothing run since (`tools/board.py BOARD reboot` first; the tool
takes the board as it finds it), and `after-suite` the separate stage the
pass ran after its suite until 2026-12-01, whose records stay in the history
and compare with nothing new. `--carts` is part of it too: a cart
measures after the carts before it. So is a screen started the other way up
than the board's own (`turned`, Settings' Screen): it has other buffers and
another compositor, so it keeps a history of its own, which no ledger shows.
A record written before records carried a
protocol has it inferred on reading (`infer_protocol`) and marked so: the pass
records only an image it flashed, so a record of an image the run did not
flash is perf-baseline's (`fresh`), one it flashed is the pass's
(`after-suite`) unless it began within PASS_GAP of the board's record before
it, too soon for a flash, a boot and a suite, and is then `unknown`. An
unknown protocol is compared with nothing.

THE COMPARISON. Each metric beside the newest earlier record at a DIFFERENT
commit under the SAME protocol (a rerun of the same image compares with what
came before it; with no such record the block says so and flags nothing), with
its change in %, and a line when the radio's holders differ between the
two (`radio_change`: a station up is internal SRAM). A change is flagged past the metric's noise band: the larger of
the unit's default (DEFAULT_BAND) and three times the samples' relative median
absolute deviation in either run, and only when it also moves by more than the
unit's absolute floor (MIN_MOVE), so a 3 ms frame cannot flag on a 10%
swing of 0.3 ms. Internal SRAM has its own band and floor (SRAM_BAND,
SRAM_MIN_MOVE): its numbers repeat to within half a KiB, and a part that
moves says which part took it (`sram_moves`).

THE GATE (`verdict`) holds a `pass` record's metric to the median of the
board's last runs rather than to one run; the suite's checks fail on it after
a second reading (tests/glass/perf.py), and an intended move is accepted with
tools/perf_accept.py. A metric the record names in its `worse` (the suite's
checks failed on it) is no baseline's: a regression stays a failure on every
pass until it is fixed or accepted, never the median the next runs are held
to. A metric with a baseline that this run measured nothing for is LOST,
which fails as WORSE does. The block a pass prints sets each metric beside
that baseline.

The committed numbers are `docs/perf/ledger.md`, which tools/perf_ledger.py
writes from these records when someone chooses; this tool measures and
remembers them for the next pass, it does not publish them.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)


FORMAT = 1

# Why a run measures no signed module (the coordinator's passes name the key).
NO_KEY = "neither $MOYBYTE_BENCH_KEYS nor $MOYBYTE_OTA_SIGNING_KEY names a key"
COMPILED = "Jet Teapot"
COMPILED_FOLDER = "jet_teapot.moy"
# The native run's consent: full_access for the app the pushed folder is
# (app_perms.app_id: a pushed cart's id is its folder's), so the row runs the
# native module whatever Settings' switch was left at (app_perms.native_on).
COMPILED_OPT = ("[ws.consent.opt(__import__('app_perms').app_id(c), 'full_access', True) "
                "for c in ws.carts.all if (c.get('path') or '').rstrip('/')"
                ".endswith('/' + %r)]" % COMPILED_FOLDER)
# The Retro bench's consent for the folder it pushes Retro to: full access
# (its modules are unsigned) and the Roms grant its manifest asks for. A module
# that asks for a start of its own runs under the console until the next start:
# the bench reads it over the console's channel.
RETRO_OPT = ("setattr(__import__('game_boot'), 'able', lambda: False) or [ws.consent.opt(__import__('app_perms').app_id(c), p, True) "
             "for c in ws.carts.all if (c.get('path') or '').rstrip('/')"
             ".endswith('/' + %r) for p in ('full_access', 'files:roms')]")
# A ROM opened as Files opens a file: the intents' route, asked as the shell.
RETRO_OPEN = ("(lambda I: I.INTENTS.open_with(I.SHELL, %r, False))"
              "(__import__('intents'))")
# The chips Jet Teapot's native module is built for beside its wasm one
# (`jet_cart.py --native`): the same C++ on the console's two tiers, read as
# "Jet Teapot native uncapped" beside "Jet Teapot uncapped". The wasm one is
# the cart as published, with no native module: a cart carrying both keeps
# the VM for its run whichever module runs (native/moy_play/moy_play.h, THE
# VM-FREE RULE), so its wasm run is not the one the metric's history holds.
NATIVE_CHIPS = ("esp32s3", "esp32p4")
# The native (ELF) tier's cart: the SDK's game fixture (tests/fixtures/elf).
NATIVE = "Game Native"
NATIVE_FOLDER = "elf_game.moy"

# THE CYCLE: one cart per runtime opened and closed CYCLES times after one
# open that warms it, each open played CYCLE_SECS, the memory read after each
# (Stage.cycle). Python's is
# the probe's quiet cart and Lua's a seed every console carries; the compiled
# and native tiers' are built here (COMPILED, NATIVE).
CYCLES = 5
CYCLE_SECS = 3.0
# What the last read waits first: a cart's close may save a file, whose text
# the saver holds until it has been idle SAVE_IDLE_MS (moy_save.c, 2 s).
CYCLE_REST_SECS = 3.0
CYCLE_CARTS = (("python", "Star Catcher"), ("lua", "Sakura Lua"),
               ("wasm", COMPILED), ("elf", NATIVE))

# Seconds of drawn-frame counter a cart is read over (two 2 s windows), after
# a SETTLE_SECS settle; PERF samples taken under PERF DIAG after the first,
# which straddles the switch. A capped cart moves under 1% between windows
# of one run and about 2% between runs, so two windows after a 2 s settle
# keep its median within the 5% band (docs/testing_2026-12.md appendix A4).
FPS_SECS = 4.0
SETTLE_SECS = 2.0
PERF_SAMPLES = 2
# Jet Teapot's frame cost follows the teapot's turn, 39 to 54 ms on an S3
# over about 9 s: two samples read whichever half of the turn they landed on.
COMPILED_SAMPLES = 5
# PERF's phases a PICO-8 bench cart's record keeps (its condition `split`):
# the loop's work, the cart's update and draw, the console's draw and flush.
SPLIT = ("busy", "logic", "render", "draw", "flush")
IDLE_SECS = 6.0
DRAG_FRAMES = 300
# Times the system menu is opened over the idle desk, and closed, for each
# one's first frame.
MODAL_OPENS = 5
# The next frame `ws.frame` draws timed once (the board's `ticks_us`), into
# `ws._modal_us`, and the system menu opened or closed for it.
_MODAL_ARM = ("import time\n"
              "ws._modal_us = None\n"
              "def _modal_once(dt, _f=ws.frame):\n"
              "    t = time.ticks_us()\n"
              "    r = _f(dt)\n"
              "    ws._modal_us = time.ticks_diff(time.ticks_us(), t)\n"
              "    del ws.frame\n"
              "    return r\n"
              "ws.frame = _modal_once\n"
              "ws.toggle_sysmenu()")
# The tree pages' phase (`tree_pages`): from the next frame on (`_tp_on`),
# each painted frame's wall time and end and the Settings page it drew
# (`SettingsLayer._view`), and the frame the pointer's press was first seen; and
# the rect of a window's content or the console's.
_TREE = (
    "import time\n"
    "def _tp_on():\n"
    "    ws._tp = []\n"
    "    ws._tp_down = None\n"
    "    def f(dt, _f=ws.frame):\n"
    "        n = ws.frame_state.frames_drawn\n"
    "        t = time.ticks_us()\n"
    "        if ws._tp_down is None and ws.pointer.down:\n"
    "            ws._tp_down = t\n"
    "        r = _f(dt)\n"
    "        if ws.frame_state.frames_drawn != n:\n"
    "            e = time.ticks_us()\n"
    "            ws._tp.append((time.ticks_diff(e, t), e, ws.settings_layer._view))\n"
    "        return r\n"
    "    ws.frame = f\n"
    "def _tp_off():\n"
    "    try:\n"
    "        del ws.frame\n"
    "    except AttributeError:\n"
    "        pass\n"
    "def _tp_rect(kind):\n"
    "    for w in getattr(ws.wm, 'windows', {}).values():\n"
    "        if w.kind == kind:\n"
    "            return tuple(w.content_rect())\n"
    "    lay = ws.layout\n"
    "    return (lay.cx, lay.cy, lay.cw, lay.ch)\n"
    "def _tp_close():\n"
    "    if 'settings' in getattr(ws.wm, 'windows', {}):\n"
    "        ws.wm.close_window_kind('settings')\n"
    "    elif ws.wm.top_kind() == 'settings':\n"
    "        ws.settings_layer.leave()\n"
    "def _tp_runs():\n"
    "    return ws.run.player.tree.engine.run_count\n")
TREE_OPENS = 5              # Settings opened over the idle desk, the median of their first frames
TREE_SWIPE = 20             # the frames a scroll's drag takes
LONG_LIST = "Long List"     # the app of a thousand rows the long list's scroll measures, pushed for it
_APPS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "fixtures", "apps")
LONG_LIST_DIR = os.path.join(_APPS, "long_list.moy")
MIXED_ROWS = "Mixed Rows"   # ... and the page of settings rows
MIXED_WINDOW = (409, 360)   # its window on a desk, whatever size an app opens at there
LONG_PAGE = "tz"            # Settings' longest list of rows, the same on every console: the image's
TREE_SCROLLS = 3            # its scrolls, and Settings' longest page's, each put back before the next
MIXED_ROWS_DIR = os.path.join(_APPS, "mixed_rows.moy")

# A Python cart's frame early and late in one run (`climb`): the loop's work
# for each frame that drew, from one `ws.frame` to the next (a paced game does
# not sleep), kept on the board over the two spans of CLIMB_SPANS (ms from the
# arming). Nothing is asked of the console between: a word compiled there
# moves the heap the frames run on.
CLIMB_SPANS = ((1000, 4000), (19000, 22000))
_CLIMB = (
    "import time\n"
    "from array import array\n"
    "def _climb_on():\n"
    "    us = time.ticks_us\n"
    "    diff = time.ticks_diff\n"
    "    fs = ws.frame_state\n"
    "    rows = [array('H', bytes(1024)) for _ in range(2)]\n"
    "    n = [0, 0]\n"
    "    t0 = us()\n"
    "    last = [t0, False]\n"
    "    def f(dt, _f=ws.frame):\n"
    "        t = us()\n"
    "        if last[1]:\n"
    "            ms = diff(t, t0) // 1000\n"
    "            for k in (0, 1):\n"
    "                if %r[k][0] <= ms < %r[k][1] and n[k] < 512:\n"
    "                    rows[k][n[k]] = min(diff(t, last[0]), 65535)\n"
    "                    n[k] += 1\n"
    "        last[0] = t\n"
    "        d = fs.frames_drawn\n"
    "        r = _f(dt)\n"
    "        last[1] = fs.frames_drawn != d\n"
    "        return r\n"
    "    ws._climb = (rows, n)\n"
    "    ws.frame = f\n"
    "def _climb_off():\n"
    "    rows, n = ws._climb\n"
    "    del ws.frame, ws._climb\n"
    "    return [list(rows[k][:n[k]]) for k in (0, 1)]\n" % (CLIMB_SPANS, CLIMB_SPANS))

# Loop frames per drawn frame past which a loop spins rather than paces.
SPIN_RATIO = 4.0

# The default noise band a unit's change must pass to be flagged, in %, and the
# least absolute move that can flag at all.
DEFAULT_BAND = {"fps": 5.0, "ms": 10.0, "us": 25.0, "KiB": 5.0, "/min": 25.0, "count": 25.0}
MIN_MOVE = {"fps": 1.0, "ms": 1.0, "us": 500.0, "KiB": 32.0, "/min": 2.0, "count": 2.0}
# How many MADs of spread a change must clear when the samples are noisier
# than the default band.
MAD_K = 3.0

# Internal SRAM's own band and floor, in % and KiB: a metric made with
# sram=True carries them in place of its unit's. An image's idle desk
# repeats its internal free to within half a KiB from pass to pass on every
# console (the after-suite history to 2026-12-01: the T-Deck 104.7-104.9,
# the Guition P4 114.7-115.0, the Waveshare P4 175.7-176.1, the Guition S3
# 72.4-72.8 across a dozen commits each), where PSRAM's KiB swing by tens.
# The KiB unit's 32 KiB floor read the Guition P4's USB host taking 12 KiB
# (db6e01ed) and the CoreS3 losing 12.5 KiB (443e936f) as no move at all.
# Four times the worst spread is 2 KiB; the band's 1% keeps a 200 KiB heap's
# floor at that.
SRAM_BAND = 1.0
SRAM_MIN_MOVE = 2.0

# The largest free block is read in TLSF's size classes (ESP-IDF's heap):
# each power of two splits into TLSF_CLASSES steps, so a 160-168 KiB block
# moves in 8 KiB steps, and a block a few bytes over a class edge reads one
# class or the next from one boot to another of the same image. Its floor is
# one step at its size: two steps are a move.
TLSF_CLASSES = 16


def tlsf_step_kib(kib):
    """One TLSF size class's width at a block of `kib` KiB, in KiB."""
    if not kib or kib < 1:
        return 0.0
    top = 1
    while top * 2 <= kib * 1024:
        top *= 2
    return top / TLSF_CLASSES / 1024.0

# THE GATE (`verdict`): the baseline is the median of the board's last
# BASE_N records under the protocol at other commits, after the newest
# accept of the metric (tools/perf_accept.py), leaving out each record's
# `worse` (the metrics its suite failed on); with fewer than WARM of them
# the board is warming and nothing gates. The band is the largest of the
# metric's own band, HIST_K relative MADs of those values and RUN_K of the
# run's own samples (docs/testing_2026-12.md section 5, "The bound rule").
BASE_N = 10
WARM = 5
HIST_K = 4.0
RUN_K = 3.0

HIGHER = "higher"
LOWER = "lower"

FRESH = "fresh"
AFTER_SUITE = "after-suite"
PASS = "pass"
UNKNOWN = "unknown"
ACCEPT = "accept"
# The gate's flags: past the band the worse way, and a metric with a
# baseline that the run measured nothing for. Both fail a check.
WORSE = "WORSE"
LOST = "LOST"
FAILS = (WORSE, LOST)
# An information-only metric (`metric(..., gated=False)`): recorded and shown
# beside its baseline, never WORSE or LOST. A number the board does not
# control, such as a transfer whose time is the air's, is one.
INFO = "info"
# A metric judged over its run and the runs before it (`over`, ROOM_OVER):
# its one reading is past the band and the median of them is not. No failure,
# and the pass says it under its table (`notes`).
ONE = "one reading"
WARMING = "warming"
STARTS = (FRESH, AFTER_SUITE, PASS)
# Seconds a board pass needs at the least between one perf stage and its next
# on the same board: a flash, a boot and a suite.
PASS_GAP = 120.0

# The boot animation's metrics (`boot anim <name>`): (name, the dev channel's
# start `anim` field, unit, direction, band %, floor). One boot is one reading,
# and the Guition P4 over six reboots of one image (2026-12-05) read fps
# 35.2-36.0, dropped 10-12 of its 30 fps slots, the gap 57 or 76 ms (one slot
# flips it), the draw max 56.5-59.1 ms and the mean 20.1-20.5 ms. The bands
# are floors: the gate widens each by the board's own history (HIST_K).
BOOT_ANIM = "boot anim"
BOOT_ANIM_SPEC = (
    ("fps", "fps", "fps", HIGHER, 5.0, 1.0),
    ("dropped", "dropped", "frames", LOWER, 25.0, 4.0),
    ("gap", "gap_ms_max", "ms", LOWER, 35.0, 34.0),
    ("draw max", "draw_us_max", "us", LOWER, 25.0, 500.0),
    ("draw avg", "draw_us_avg", "us", LOWER, 10.0, 500.0),
)
# Seconds the phase waits for an animation still playing to hand back: its
# length (MOY_BOOT_ANIM_DURATION_MS, 3.8 s) and the frames the console owed
# it, with room to spare.
BOOT_ANIM_WAIT_S = 15.0


# -- the record ----------------------------------------------------------------


def metric(value, unit, better, samples=None, n=None, sram=False, gated=True):
    """One measurement: `value` None when the board could not take it (a
    lever it lacks is absent, never 0). `sram`: internal SRAM's band and
    floor (SRAM_BAND, SRAM_MIN_MOVE) in place of the unit's. `gated` False:
    information only (INFO)."""
    samples = [round(float(s), 3) for s in (samples or ())
               if isinstance(s, (int, float))]
    m = {"value": None if value is None else round(float(value), 2),
         "unit": unit, "better": better,
         "n": len(samples) if n is None else n, "samples": samples}
    if sram:
        m["band"] = SRAM_BAND
        m["min_move"] = SRAM_MIN_MOVE
    if not gated:
        m["gated"] = False
    return m


def gated(m):
    """Whether a metric (or a record's reading of it) gates (INFO)."""
    return (m or {}).get("gated", True) is not False


def min_move(m):
    return m.get("min_move", MIN_MOVE.get(m["unit"], 0.0))


def git_head(root=ROOT):
    """This tree's commit, `+` when tracked files differ from it."""
    try:
        head = subprocess.run(["git", "-C", root, "rev-parse", "--short=8", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "?"
    dirty = subprocess.run(["git", "-C", root, "diff", "--quiet", "HEAD", "--"],
                           capture_output=True).returncode != 0
    return head + ("+" if dirty else "")


def image_facts(path):
    """(sha256 prefix, bytes) of the image file, (None, None) without one."""
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()[:12], os.path.getsize(path)
    except OSError:
        return None, None


def record(board, metrics, commit, image=None, secs=None, conditions=None,
           errors=None, date=None, tree=None, protocol=None):
    return {
        "format": FORMAT,
        "board": board,
        "date": date or datetime.datetime.now().isoformat(timespec="seconds"),
        "commit": commit or "?",
        "image": image or {},
        "tree": tree or git_head(),
        "secs": None if secs is None else round(secs, 1),
        "conditions": conditions or {},
        "protocol": protocol,
        "metrics": metrics,
        "errors": errors or {},
    }


def history_dir():
    return os.environ.get("MOYBYTE_PERF_DIR") or os.path.join(
        os.path.expanduser("~"), ".cache", "moybyte-perf")


def history_path(board):
    return os.path.join(history_dir(), "%s.jsonl" % board)


def append(rec, path=None):
    """`rec` at the end of its board's history. A metric that is the last
    record's to the digit is in `same` by its name alone, and `history` puts
    it back, so the file and its reader's eye hold what moved."""
    path = path or history_path(rec["board"])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    before = history(rec["board"], path)
    if before and "metrics" in rec:
        last = before[-1].get("metrics") or {}
        same = [n for n, m in rec["metrics"].items() if last.get(n) == m]
        rec = dict(rec, same=same, metrics={n: m for n, m in rec["metrics"].items() if n not in same})
    with open(path, "a") as f:
        f.write(json.dumps(rec) + "\n")
    return path


def history(board, path=None, accepts=False):
    """Every record of `board`, oldest first, each with its protocol (a record
    written before records carried one has it inferred); a line that does not
    parse is skipped, and so is an accept (tools/perf_accept.py) unless
    `accepts` asks for those alone."""
    path = path or history_path(board)
    out = []
    try:
        with open(path) as f:
            for line in f:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(rec, dict) or rec.get("format") != FORMAT:
                    continue
                if (rec.get("kind") == ACCEPT) != accepts:
                    continue
                if accepts:
                    out.append(rec)
                    continue
                if not isinstance(rec.get("protocol"), dict):
                    rec["protocol"] = infer_protocol(rec, out[-1] if out else None)
                last = (out[-1].get("metrics") or {}) if out else {}
                if "same" in rec:
                    own, same = rec["metrics"], set(rec.pop("same"))
                    rec["metrics"] = {n: own.get(n, m) for n, m in last.items() if n in own or n in same}
                    rec["metrics"].update(own)
                out.append(rec)
    except OSError:
        pass
    return out


def previous(records, rec):
    """The newest record before `rec` taken at a different commit under the
    same protocol, or None (always None when `rec`'s protocol is unknown)."""
    for r in reversed(records):
        if r is rec or r == rec:
            continue
        if r.get("commit") != rec.get("commit") and same_protocol(r, rec):
            return r
    return None


# -- the protocol --------------------------------------------------------------


def protocol(start, carts=None, turned=False):
    """How the board got to its measurement: `start` FRESH or AFTER_SUITE,
    `carts` the titles run in place of the #66 roster, in their order (None:
    the roster), `turned` a screen started the other way up than the board's
    own (`is_turned`), named only where it was."""
    p = {"start": start, "carts": None if carts is None else list(carts)}
    if turned:
        p["turned"] = True
    return p


def is_turned(b, board_dir):
    """Whether this start holds the screen turned a quarter from the board's
    own (board.toml [panel] orientations, Settings' Screen): another
    compositor and other buffers, so a history of its own."""
    from tools import board_config
    ways = board_config.orientations(board_dir)
    if ways is None:
        return False
    now = b.pyval("ws.toggles.screen()")
    return now is not None and now[0].split("_")[0] != ways[0]


def protocol_key(p):
    """What two records must share to be compared, or None (unknown)."""
    p = p if isinstance(p, dict) else {}
    if p.get("start") not in STARTS:
        return None
    carts = p.get("carts")
    key = p["start"], None if carts is None else tuple(carts)
    return key + ("turned",) if p.get("turned") else key


def same_protocol(a, b):
    k = protocol_key((a or {}).get("protocol"))
    return k is not None and k == protocol_key((b or {}).get("protocol"))


def protocol_name(p):
    p = p if isinstance(p, dict) else {}
    name = p.get("start") if p.get("start") in STARTS else UNKNOWN
    if p.get("carts") is not None:
        name += " (carts: %s)" % ", ".join(p["carts"])
    if p.get("turned"):
        name += ", turned"
    if p.get("inferred"):
        name += ", inferred"
    return name


def _start(rec):
    """The record's start as a datetime (its date is when it was written,
    `secs` after the stage began), or None."""
    try:
        end = datetime.datetime.fromisoformat(rec["date"])
    except (KeyError, TypeError, ValueError):
        return None
    return end - datetime.timedelta(seconds=rec.get("secs") or 0)


def infer_protocol(rec, before=None):
    """The protocol of a record written before records named one, from the
    record and the board's record `before` it."""
    flashed = (rec.get("image") or {}).get("flashed")
    start = UNKNOWN
    if flashed is False:
        start, why = FRESH, "an image the run did not flash: perf-baseline's"
    elif flashed is True:
        began = _start(rec)
        try:
            prev_end = datetime.datetime.fromisoformat((before or {})["date"])
        except (KeyError, TypeError, ValueError):
            prev_end = None
        if began is not None and prev_end is not None and \
                (began - prev_end).total_seconds() < PASS_GAP:
            why = ("an image it flashed, begun too soon after the board's "
                   "record before it for a suite between them")
        else:
            start, why = AFTER_SUITE, "an image it flashed: the board pass's stage"
    else:
        why = "the record does not say whether the run flashed its image"
    return dict(protocol(start), inferred=why)


# -- the comparison ------------------------------------------------------------


def rel_mad(samples):
    """The samples' median absolute deviation over their median's size, or
    None when there are too few samples (fewer than 3) to say."""
    s = [x for x in samples or () if isinstance(x, (int, float))]
    if len(s) < 3:
        return None
    med = statistics.median(s)
    if not med:
        return None
    return statistics.median(abs(x - med) for x in s) / abs(med)


def band(m, prev=None):
    """The % a change of metric `m` must pass to be flagged."""
    b = m.get("band", DEFAULT_BAND.get(m["unit"], 10.0))
    for x in (m, prev):
        r = rel_mad((x or {}).get("samples"))
        if r is not None:
            b = max(b, MAD_K * 100.0 * r)
    return b


def compare(rec, prev):
    """[(name, metric, previous value, change %, band %, flag)] in the
    record's order. `flag` is "WORSE", "better" or "" -- a move past the band
    and the unit's absolute floor, read by the metric's direction -- or INFO
    for a metric that does not gate."""
    if prev is not None and not same_protocol(rec, prev):
        raise ValueError("not compared: %s's record is %s, %s's %s" % (
            rec.get("commit", "?"), protocol_name(rec.get("protocol")),
            prev.get("commit", "?"), protocol_name(prev.get("protocol"))))
    rows = []
    old = (prev or {}).get("metrics", {})
    for name, m in rec["metrics"].items():
        p = old.get(name)
        pv = None if p is None else p.get("value")
        v = m.get("value")
        change = flag = None
        bd = band(m, p)
        if v is not None and pv is not None:
            if pv:
                change = 100.0 * (v - pv) / abs(pv)
            moved = abs(v - pv) > min_move(m)
            if moved and (change is None or abs(change) > bd):
                up = v > pv
                flag = "better" if up == (m.get("better") == HIGHER) else "WORSE"
        if not gated(m):
            flag = INFO
        rows.append((name, m, pv, change, bd, flag or ""))
    return rows



# -- the gate ------------------------------------------------------------------


def accept_record(board, name, why, date=None):
    """An accept: `name`'s baseline restarts from the runs after it, an
    intended move with its issue (`why`), never a band widened in code.
    `name` "*" accepts every metric of the board."""
    return {"format": FORMAT, "kind": ACCEPT, "board": board, "metric": name,
            "why": why,
            "date": date or datetime.datetime.now().isoformat(timespec="seconds")}


def _readings(records, rec, name, accepts):
    """(record, its metric `name`) of the records before `rec` under its
    protocol, the newest first, none older than the newest accept of `name`
    (or of "*")."""
    since = max((a.get("date") or "" for a in accepts
                 if a.get("metric") in (name, "*")), default="")
    for r in reversed(records):
        if r is rec or r == rec:
            continue
        if since and (r.get("date") or "") <= since:
            return
        if not same_protocol(r, rec):
            continue
        m = (r.get("metrics") or {}).get(name)
        if m is None and name.startswith("drift "):
            m = _drift_reading(r, name)
        if m is not None and name.startswith(END):
            m = _end_reading(r, name, m)
        if m is not None:
            yield r, m


def baseline(records, rec, name, accepts=()):
    """(median or None, values): `name` over the newest BASE_N records
    that took it (a reading of nothing counts toward the BASE_N, so a metric
    a board stopped being able to read stops gating once its last BASE_N
    runs read nothing) before `rec` under its protocol at other commits, none older than the
    newest accept of `name` (or of "*"), and none whose suite failed on it
    (the record's `worse`): a regression is never its own baseline. The
    median is None while fewer than WARM records hold a value: the board is
    warming."""
    vals, seen = [], 0
    for r, m in _readings(records, rec, name, accepts):
        if r.get("commit") == rec.get("commit") or name in (r.get("worse") or ()):
            continue
        seen += 1
        if isinstance(m.get("value"), (int, float)):
            vals.append(m["value"])
        if seen == BASE_N:
            break
    return (statistics.median(vals) if len(vals) >= WARM else None), vals


def _over(records, rec, name, m, accepts):
    """The values metric `m` is judged by: its own and, where it is judged
    over more runs, the newest before it, a failed run's too."""
    vals = [m["value"]]
    for _r, was in _readings(records, rec, name, accepts):
        if len(vals) >= m.get("over", 1):
            break
        if isinstance(was.get("value"), (int, float)):
            vals.append(was["value"])
    return vals


def _drift_reading(r, name):
    """A `drift ` metric's reading of a record from before the drift joined
    the metrics (tools/perf_drift.py), from its `drift` block, or None."""
    import perf_drift
    v = perf_drift.of_block(r.get("drift") or {}).get(name[len("drift "):])
    return None if v is None else {"value": v}


def gate_band(m, values):
    """The % the gate allows `m` from its baseline (THE GATE)."""
    b = m.get("band", DEFAULT_BAND.get(m["unit"], 10.0))
    for k, xs in ((HIST_K, values), (RUN_K, m.get("samples"))):
        r = rel_mad(xs)
        if r is not None:
            b = max(b, k * 100.0 * r)
    return b


def verdict(records, rec, name, m=None, accepts=()):
    """{"baseline", "n", "band", "change", "flag"} of metric `name` (`m`,
    else the record's) against the board's history. `flag` is WORSE or
    "better" past the band and the floor, LOST where the metric has a
    baseline and measured nothing (its value None), "warming" with too few
    records, INFO for a metric that does not gate (its change still
    reported), else "". A metric judged `over` N runs is judged by the median
    of its reading and the N - 1 before it (`value`, of `readings`), ONE where
    its reading alone is past the band, and warming with fewer than N."""
    m = m or rec["metrics"][name]
    base, vals = baseline(records, rec, name, accepts)
    out = {"baseline": base, "n": len(vals), "band": gate_band(m, vals),
           "change": None, "flag": "", "value": m.get("value")}
    v = m.get("value")
    if not gated(m):
        if base and v is not None:
            out["change"] = 100.0 * (v - base) / abs(base)
        out["flag"] = INFO
        return out
    over = _over(records, rec, name, m, accepts) if v is not None else []
    if m.get("over"):
        out["readings"] = over
    if base is None or over and len(over) < m.get("over", 1):
        out["flag"] = WARMING
        return out
    if v is None:
        out["flag"] = LOST
        return out

    def judged(v):
        change = 100.0 * (v - base) / abs(base) if base else None
        past = abs(v - base) > min_move(m) and (change is None or abs(change) > out["band"])
        return change, "" if not past else "better" if (v > base) == (
            m.get("better") == HIGHER) else WORSE
    out["value"] = statistics.median(over)
    out["change"], out["flag"] = judged(out["value"])
    if len(over) > 1 and not out["flag"] and judged(v)[1] == WORSE:
        out["flag"] = ONE
    return out


def notes(rec, verdicts):
    """What the pass says under its table of the metrics judged over more runs
    than one: a reading past the band that the median of them is not, and a
    metric that is not judged yet. No failure, and never silent."""
    out = []
    for name, v in verdicts.items():
        got = v.get("readings")
        m = rec["metrics"].get(name) or {}
        if got is None:
            continue
        said = name[len(END):] if name.startswith(END) else name
        if v["flag"] == ONE:
            out.append("%s %d against %d, one reading; judged over %d: %d" % (
                said, m["value"], v["baseline"], m["over"], v["value"]))
        elif v["flag"] == WARMING:
            out.append("%s %s, not judged yet: %s%d of the %d runs its baseline needs" % (
                said, _num(m["value"], m["unit"]), "" if m["over"] == 1 else
                "%d of the %d readings it is judged by, " % (len(got), m["over"]), v["n"], WARM))
    return out


def lost(records, rec, labels, accepts=()):
    """The metrics a phase of `labels` measured in the board's history (a
    baseline under the gate) that `rec` lacks: the phase failed (its error
    is the record's) and measured nothing, which fails as a LOST metric."""
    have = rec.get("metrics") or {}
    seen = []
    for r in records:
        for name, m in (r.get("metrics") or {}).items():
            if name not in have and name not in seen and gated(m) and any(
                    name == lb or name.startswith(lb + " ") for lb in labels):
                seen.append(name)
    return [n for n in seen if baseline(records, rec, n, accepts)[0] is not None]


def gate(rec, records=None, accepts=None):
    """{name: verdict} for every metric of `rec`, and a LOST verdict (with
    its `unit`) for each one a phase that failed in `rec` (its `errors`)
    measured before (`lost`), against the board's history (read from its
    file when not given)."""
    if records is None:
        records = history(rec["board"])
    if accepts is None:
        accepts = history(rec["board"], accepts=True)
    out = {name: verdict(records, rec, name, m, accepts)
           for name, m in rec["metrics"].items()}
    for name in lost(records, rec, list(rec.get("errors") or ()), accepts):
        base, vals = baseline(records, rec, name, accepts)
        unit = next(((r.get("metrics") or {})[name]["unit"] for r in reversed(records)
                     if name in (r.get("metrics") or {})), "")
        out[name] = {"baseline": base, "n": len(vals), "band": 0.0,
                     "change": None, "flag": LOST, "unit": unit}
    return out


def sram_moves(rec, prev):
    """The internal SRAM parts that moved between `prev` and `rec`, past the
    SRAM floor: [(part, KiB change)], the largest first."""
    if prev is None:
        return []
    out = []
    old = prev.get("metrics") or {}
    for name, m in rec["metrics"].items():
        if not name.startswith("sram "):
            continue
        v, pv = m.get("value"), (old.get(name) or {}).get("value")
        if v is not None and pv is not None and abs(v - pv) > min_move(m):
            out.append((name[len("sram "):], v - pv))
    return sorted(out, key=lambda x: -abs(x[1]))

def radio_change(rec, prev):
    """(this run's WiFi holders, the previous run's), each a phrase, when
    the two differ, else None: a station up holds internal SRAM of its own
    (an SSH password keeps one up at rest), so a heap row moved by it is
    the board's state, not the image. None too when either run did not
    record its holders."""
    if prev is None:
        return None
    a = (rec.get("conditions") or {}).get("wifi_held")
    b = (prev.get("conditions") or {}).get("wifi_held")
    if a is None or b is None or sorted(a) == sorted(b):
        return None
    return tuple(", ".join(sorted(x)) or "nothing" for x in (a, b))


def radio_text(rec, prev):
    """radio_change as a sentence, or "" where the holders are the same: what
    the pass's block and a failing check on internal SRAM say."""
    held = radio_change(rec, prev)
    if held is None:
        return ""
    return ("WiFi held by %s while it measured, by %s in %s's run: the "
            "station's internal SRAM is in one heap and not the other"
            % (held[0], held[1], prev.get("commit", "?")))


def _num(v, unit):
    if v is None:
        return "-"
    if unit in ("us", "KiB", "frames"):
        return "%d" % round(v)
    return "%.1f" % v


def block(rec, prev, verdicts=None):
    """The perf block a pass prints under its table for one board: each
    metric beside `prev` (the board's run before at another commit), or,
    given `verdicts` (`gate`), beside its baseline under the gate, flagged
    by it. A metric that is `prev`'s to the digit and flags nothing is only
    counted. Under the rows, the internal SRAM parts that moved since `prev`."""
    name = protocol_name(rec.get("protocol"))
    head = "%s perf  (%s, image %s, %s, %s)" % (
        rec["board"], rec.get("date", "?"), rec.get("commit", "?"),
        "%ss" % ("%.0f" % rec["secs"] if rec.get("secs") is not None else "?"),
        name)
    if verdicts is not None:
        n = max((v["n"] for v in verdicts.values()), default=0)
        if any(v["flag"] == WARMING for v in verdicts.values()) and n < WARM:
            head += ("  -- warming: %d earlier %s run%s at other commits, the "
                     "gate starts at %d" % (n, name, "" if n == 1 else "s", WARM))
        else:
            head += "  vs the median of its last %d %s runs" % (n, name)
    elif prev is None and protocol_key(rec.get("protocol")) is None:
        head += "  -- its protocol is unknown: compared with nothing"
    elif prev is None:
        head += ("  -- no earlier %s run at another commit: this is the "
                 "baseline, nothing flagged" % name)
    else:
        head += "  vs %s (%s)" % (prev.get("commit", "?"), prev.get("date", "?"))
    rows = [("metric", "unit", "value", "n", "base" if verdicts is not None else "prev",
             "change", "band", "")]
    flagged = gone = still = 0
    was = (prev or {}).get("metrics") or {}
    if verdicts is not None:
        table = [(k, rec["metrics"].get(k) or metric(None, v.get("unit", ""), None, n=0),
                  v["baseline"], v["change"], v["band"], v["flag"])
                 for k, v in verdicts.items()]
    else:
        table = compare(rec, prev)
    for mname, m, pv, change, bd, flag in table:
        if flag == WORSE:
            flagged += 1
        elif flag == LOST:
            gone += 1
        elif was.get(mname) == m:
            still += 1
            continue
        rows.append((mname, m["unit"], _num(m.get("value"), m["unit"]),
                     str(m.get("n", "")), _num(pv, m["unit"]),
                     "-" if change is None else "%+.1f%%" % change,
                     "%.0f%%" % bd,
                     {WORSE: "<<< WORSE", LOST: "<<< LOST: measured nothing",
                      "better": "better", INFO: "info, not gated"}.get(flag, "")))
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]) - 1)]
    lines = [head]
    for r in rows:
        lines.append(("  " + "  ".join(c.rjust(w) if i in (2, 3, 4, 5, 6)
                                        else c.ljust(w)
                                        for i, (c, w) in enumerate(zip(r, widths)))
                      + "  " + r[-1]).rstrip())
    if still:
        lines.append("  %d more the same as in %s" % (still, prev.get("commit", "?")))
    for ename, why in sorted((rec.get("errors") or {}).items()):
        lines.append("  ! %s: %s" % (ename, why))
    moved = sram_moves(rec, prev)
    if moved:
        lines.append("  internal SRAM since %s: %s" % (
            prev.get("commit", "?"),
            ", ".join("%s %+.1f KiB" % (p, d) for p, d in moved)))
    held = radio_text(rec, prev)
    if held:
        lines.append("  ! " + held)
    if flagged:
        lines.append("  %d metric%s moved WORSE past %s band"
                     % (flagged, "" if flagged == 1 else "s",
                        "its" if flagged == 1 else "their"))
    if gone:
        lines.append("  %d metric%s with a baseline measured nothing"
                     % (gone, "" if gone == 1 else "s"))
    return "\n".join(lines)


# -- the measurement -----------------------------------------------------------


# The wallpaper's id where it moves on its own (its cart's code runs, or its
# colours turn), else None.
MOVING_WALLPAPER = ("ws.look.wallpaper_id if ws.wallpaper.is_animating(0.016) or "
                    "getattr(ws.wallpaper, 'living', None) is not None else None")

# One read between two frames: the board's clock at the top of this frame, the
# frames drawn before it, and the collector's (collections, pause us, longest
# us since the last read), None on a build without gc.pauses().
IDLE_READ = ("(pump.last, pump.drawn, "
             "getattr(__import__('gc'), 'pauses', lambda: None)())")

_WRAP = 1 << 32


def idle_metrics(reads):
    """{name: metric} from IDLE_READ reads taken across equal windows."""
    import p4_perf
    fps, coll, longest, secs = [], 0, [], 0.0
    have_gc = all(isinstance(r[2], (list, tuple)) for r in reads)
    for a, b in zip(reads, reads[1:]):
        f = p4_perf.window_fps(a, b)
        if f is not None:
            fps.append(f)
        secs += ((b[0] - a[0]) % p4_perf._TICKS_PERIOD) / 1000.0
        if have_gc:
            coll += (b[2][0] - a[2][0]) % _WRAP
            longest.append(b[2][2])
    out = {"desk idle fps": metric(statistics.median(fps) if fps else None,
                                   "fps", HIGHER, fps)}
    out["desk idle gc collections"] = metric(
        coll * 60.0 / secs if have_gc and secs else None, "/min", LOWER,
        n=len(longest))
    out["desk idle gc longest pause"] = metric(
        max(longest) if longest else None, "us", LOWER, longest)
    return out


def heap_metrics(line):
    """{name: metric} from a HEAPCAPS line (shell_bench.parse_heapcaps)."""
    import shell_bench
    hc = shell_bench.parse_heapcaps(line)

    def kib(key, i, sram=False):
        v = hc.get(key)
        return metric(None if v is None or len(v) <= i else v[i] / 1024.0,
                      "KiB", HIGHER, n=1, sram=sram)
    out = {"heap sram free": kib("sram", 1, True),
           "heap sram largest": kib("sram", 2, True),
           "heap sram low": kib("sram", 3, True),
           "heap psram free": kib("psram", 1),
           "heap psram largest": kib("psram", 2),
           "heap psram low": kib("psram", 3)}
    largest = out["heap sram largest"]
    if largest["value"] is not None:
        largest["min_move"] = max(SRAM_MIN_MOVE, tlsf_step_kib(largest["value"]))
    for name, i in (("heap gc held", 0), ("heap gc live", 1)):
        m = kib("gc", i)
        m["better"] = LOWER
        out[name] = m
    return out


# THE ROOM (#389): what each heap can give one allocation, beside what it
# has free. The ROOM line (native/moy_kernel/moy_loop_board.c, w_room) reads
# PSRAM's free bytes, largest block and room (the whole pages its free blocks
# hold where big blocks are pages: what a compiled cart's load and a gc
# area's growth count on), internal SRAM's free and largest, and the gc
# heap's free and longest run after a collect. The code area's longest free
# run is the CODE line's (`code largest`). Each is read at the session's
# boot (the start probe) and its end (the end probe's `end ` metrics,
# ROOM_END), and gated against the board's history; a heap a board lacks
# reads None. The Lua heap is no region of its own: its blocks are PSRAM's
# and internal SRAM's, its bytes the OWNERS line's.
#
# A free heap's room moves by what the session's last blocks happened to
# split: the floors are a page window's worth on PSRAM's room (ROOM_PAGES_MOVE)
# and a few gc blocks' runs on the gc heap's.
#
# THE GC HEAP'S LONGEST RUN gates nowhere: no allocation needs one. Where no
# run fits a request the heap collects and adds an area at least the request's
# size (its own size from MOYBYTE_GC_SOLO_MIN up, tools/patch_gc_solo.py), so
# a Python allocation fails where PSRAM gives no such area, never on a short
# run; a T-Deck's desk idles at 13 to 24 KiB. What a short run costs is the
# collect and the growth (`session gc grow stall longest`), and what may cut the runs
# for good is tests/test_lasting_state.py's.
ROOM_PAGES_MOVE = 256.0
ROOM_GC_MOVE = 64.0
ROOM_SPEC = (("heap psram room", "psram", 2, ROOM_PAGES_MOVE, True),
             ("heap gc free", "gc", 0, ROOM_GC_MOVE, False),
             ("heap gc largest", "gc", 1, ROOM_GC_MOVE, False))
# The figures the end probe records again as `end <name>`: every heap's free,
# largest and room at the session's end. PSRAM's largest block and its room as
# they lie then are information (END_INFO): the caches a session ends with
# stand in them, and the largest block has read 544 to 2,880 KiB on one board
# with as much free. The gate is ROOM_DROPPED's.
ROOM_END = ("heap psram free", "heap psram largest", "heap psram room",
            "heap sram free", "heap sram largest", "heap gc free", "heap gc largest",
            "code free", "code largest", "lua heap sram", "lua heap psram")
END = "end "
END_INFO = ("heap psram largest", "heap psram room")
# THE ROOM A LOAD FINDS: PSRAM's room once every cache nobody holds is
# dropped, the end probe's last step (Stage.room_dropped). A take that needs
# the room drops them (native/moy_kernel/moy_mem.h, THE CACHES), and every big
# take is pages (a gc area, a compiled cart's memory), so this is what a
# session leaves the next cart; what falls is blocks that stay between the
# free ones. THE GROWN AREAS count as room, as they count as free.
#
# What a session's last blocks split moves it by hundreds of KiB with as much
# free. A board is judged by its one reading, and by the median of its run and
# the ones before it where that has failed a run by chance (ROOM_OVER,
# `verdict`): cores3, 1 of 14 (2026-12-28, 4672 KiB with the free as ever).
#
# WHAT A GREEN ONE DOES NOT SAY. Of a lasting loss by pieces alone put into
# each run of the boards' records (2027-01-01, through `verdict`), found
# within two runs: of 384 KiB 6 of 12 on cores3 and 9 of 13 on tdeck, of 512
# KiB 9 of 12 and 10 of 13, of 768 KiB 11 of 12 and all 13; cores3's median
# finds almost none in the first run. A P4's finds megabytes of its 32 (2 MiB:
# p4 6 of 15, guition_p4 all 3) and no loss of the sizes above. A loss of
# bytes is the free's to find, in its first run.
ROOM_DROPPED = "heap psram room dropped"
ROOM_OVER = {"cores3": 3}
# Drops them, one drop a call until the ledger has none it may drop (a fit
# check for their sum gives up at once where a held one is among them), and
# answers the bytes left in such caches. New ones are refused from before the
# first drop, or the desk's next frame makes them again under the reading.
DROP_CACHES = ("(lambda M: (M.chaos(M.CHAOS_REFUSE), "
               "all(M.drop(0, True) for _ in range(257)), M.stats()[21])[2])"
               "(__import__('moy_mem'))")


@contextlib.contextmanager
def caches_dropped(b):
    """The body reads board `b` with every cache nobody holds dropped and
    none made (DROP_CACHES)."""
    try:
        left = b.pyval(DROP_CACHES, strict=True, timeout=30.0)
        if left != 0:
            raise RuntimeError("the ledger kept %r bytes of caches it may drop" % (left,))
        yield
    finally:
        b.cmd("chaos off", wait_for="CHAOS ")


def room_metrics(line):
    """{name: metric} of a ROOM line, KiB; each None where the board lacks
    the heap (`-`) or the line (an image without the word)."""
    got = {}
    for k, v in SRAM_FIELD.findall(line or "") if (line or "").startswith("ROOM ") else ():
        got[k] = [None if x == "-" else int(x) for x in v.split("/")]
    out = {}
    for name, key, i, move, gate in ROOM_SPEC:
        v = got.get(key)
        v = v[i] if v is not None and len(v) > i else None
        m = metric(None if v is None else v / 1024.0, "KiB", HIGHER, n=1, gated=gate)
        m["min_move"] = move
        out[name] = m
    return out


# THE SPARE: the ledger's caches nobody holds, which a take that needs the
# room drops (native/moy_kernel/moy_mem.h, THE CACHES). PSRAM they hold counts
# as free wherever free is judged: the drift (tools/perf_drift.py), the end's
# free (end_metrics) and the residue. The end's room is read with them gone
# (ROOM_DROPPED). A held cache, and a cache made a block of a row again, is
# memory in use.
#
# THE GROWN AREAS: PSRAM the gc heap took since the start probe (`drift heap gc
# held`) counts as free in the end's free: the drift gates it under its own
# name, and one area is one finding.
SPARED = "heap psram free"
GROWN = "drift heap gc held"


def spared(free, spare):
    """`free` KiB with the `spare` KiB counted free; None stays None."""
    return None if free is None else round(free + (spare or 0.0), 2)


def spare_of(read, prefix=""):
    """The spare KiB `read(name)` gives, or all its caches' where the image
    or the record is from before the ledger told the held ones apart."""
    v = read(prefix + "ledger spare")
    return read(prefix + "ledger caches") if v is None else v


def end_metrics(metrics, names, grown=None):
    """{"end <name>": metric} of `names` from the end probe's metrics, PSRAM's
    free with THE SPARE and the `grown` KiB of THE GROWN AREAS, and END_INFO's
    as information."""
    def value(name):
        return (metrics.get(name) or {}).get("value")
    out = {}
    for name in names:
        if name in metrics:
            m = out[END + name] = dict(metrics[name])
            if name == SPARED:
                m["value"] = spared(spared(m["value"], spare_of(value)), grown)
                m["grown"] = grown or 0.0
            if name == ROOM_DROPPED:
                m.update(value=spared(m["value"], grown), grown=grown or 0.0)
            if name in END_INFO:
                m["gated"] = False
    return out


def _end_reading(r, name, m):
    """An `end ` metric of record `r`, with THE SPARE and THE GROWN AREAS
    where the record is from before end_metrics counted them."""
    got = r.get("metrics") or {}
    if name not in (END + SPARED, END + ROOM_DROPPED):
        return m

    def value(n):
        return (got.get(n) or {}).get("value")
    v = m.get("value")
    if name == END + SPARED and "session ledger spare" not in got:
        v = spared(v, spare_of(value, "session "))
    if "grown" not in m:
        v = spared(v, value(GROWN))
    return dict(m, value=v)


def _fields(line, head):
    """{key: int or None} of a `HEAD k=v ...` line ("-" None), or None for a
    line that is not one or says `HEAD -`."""
    if not line or not line.startswith(head + " ") or line.strip() == head + " -":
        return None
    out = {}
    for k, v in SRAM_FIELD.findall(line):
        try:
            out[k] = int(v)
        except ValueError:
            out[k] = None
    return out


# The CODE line's figures (runtime/boot/dev_channel.py, code_line) the record
# keeps: metric, field, better. The store grows over the area as carts go in
# and gives it back once they went (native/moy_store/code_area.md), so the
# area's size is information, and what is gated is "code room", the area and
# the store's files together: installing a cart moves bytes from one to the
# other, and a store that kept what it no longer needs lowers the sum.
# The rest says what is installed on the board (one Retro is a megabyte of
# modules), so it is information; what a cart's open and close may leave in
# the area is the cycle's to gate (tools/perf_drift.py, CYCLE).
CODE_SPEC = (("code room", "room", HIGHER), ("code area", "area", HIGHER),
             ("code used", "used", LOWER),
             ("code free", "free", HIGHER), ("code largest", "largest", HIGHER),
             ("code held", "held", LOWER),
             ("code python", "python", LOWER), ("code lua", "lua", LOWER),
             ("code aot", "aot", LOWER), ("code elf", "elf", LOWER))
CODE_BAND = 50.0
CODE_MIN_MOVE = 512.0
# The store keeps two steps, or a step and room to move its largest file, past
# what its files take: what the sum may swing by with nothing lost.
ROOM_BAND = 15.0
ROOM_MIN_MOVE = 768.0


def code_metrics(line):
    """{name: metric} of a CODE line, KiB; each None where the board has no
    code area (`CODE -`, or no reply)."""
    got = _fields(line, "CODE") or {}
    if got.get("area") is not None and got.get("store") is not None:
        got["room"] = got["area"] + got["store"]
    out = {}
    for name, key, better in CODE_SPEC:
        v = got.get(key)
        m = metric(None if v is None else v / 1024.0, "KiB", better, n=1,
                   gated=key == "room")
        m["band"], m["min_move"] = ((ROOM_BAND, ROOM_MIN_MOVE) if key == "room"
                                    else (CODE_BAND, CODE_MIN_MOVE))
        out[name] = m
    return out


# The OWNERS line's figures (dev_channel.owners_line): metric, field.
OWNERS_SPEC = (("lua heap sram", "lua_sram"), ("lua heap psram", "lua_psram"),
               ("lua heap services", "lua_svc"), ("psram buffers", "buffers"))
# The PSRAM ledger's kinds of row (native/moy_kernel/moy_mem.c, KIND_NAMES) the
# OWNERS line carries as `psram_<kind>`, but `bufs`, which is its `buffers`.
PSRAM_KINDS = ("procs", "media", "rings", "elf", "lanes", "heap", "glass", "kernel",
               "cache", "ui")


def owners_metrics(line):
    """{name: metric} of an OWNERS line, KiB; each None where the build
    lacks its meter (`-`, or no reply)."""
    got = _fields(line, "OWNERS") or {}
    out = {}
    for name, key in OWNERS_SPEC:
        v = got.get(key)
        out[name] = metric(None if v is None else v / 1024.0, "KiB", LOWER, n=1,
                           sram=name == "lua heap sram")
    for kind in PSRAM_KINDS:
        v = got.get("psram_" + kind)
        out["psram " + kind] = metric(None if v is None else v / 1024.0, "KiB", LOWER,
                                      n=1, gated=False)
    # the most the ledger's UI kind held since the boot, and the UI engine's
    # bytes in internal SRAM, outside that kind (moy_uitree.mem)
    for name, key in (("psram ui high", "ui_high"), ("psram ui spilled", "ui_sram")):
        v = got.get(key)
        out[name] = metric(None if v is None else v / 1024.0, "KiB", LOWER, n=1, gated=False)
    return out


# THE REGION (native/moy_kernel/memory_lifetimes_2026-12.md, THE GUARDS): the kernel's
# small-block pool (native/moy_kernel/moy_kmem.h), read with the PSRAM census
# by call site outside it (kalloc_sites(2); an image from before the region
# reads every booked block), PSRAM's total and THE MARK's alive blocks
# (kalloc_late: (lost, [(ra, bytes, life)])) in one call. A board with no
# PSRAM keeps no pool and no census: kpool() and kalloc_sites() are None
# there; kalloc_late is None before the mark and on an image without it.
KMEM_READ = ("(lambda k, e: (k.kpool(), k.kalloc_sites(2), "
             "sum(r[0] for r in (e.idf_heap_info(0x400) or ())), "
             "getattr(k, 'kalloc_late', lambda: None)()))"
             "(__import__('moy_kernel'), __import__('esp32'))")
# Whether the desk still warms its covers (runtime/shell/cover_cache.py,
# prefetch_tick: armed at boot and by a store rescan, latched off once every
# cart is known), and how long the census waits for it.
COVERS_WARM = "bool(getattr(getattr(ws, 'covers', None), '_seen', False))"
WARM_SECS = 60.0


def covers_warmed(b):
    """Waits until board `b`'s desk has warmed its covers (COVERS_WARM), which
    a boot and every store rescan (a push, a removal) starts again."""
    end = time.monotonic() + WARM_SECS
    while b.pyval(COVERS_WARM, timeout=10.0, strict=True):
        if time.monotonic() > end:
            raise RuntimeError("the desk never finished warming its covers")
        b.drain(0.5)


# moy_life_t's numbers (native/moy_kernel/moy_kmem.h).
LIVES = {1: "BOARD", 2: "KEPT", 3: "RUN", 4: "BRIEF"}
# Every page host that stands at the boot asked for its drawing context
# (runtime/toolkit/ui_host.py, AppHost's ITS CONTEXT).
PAGES = """
for _h in list(ws.kept_hosts.values()) + [
        ws.pause._host, ws.confirm._host, ws.play_sheet._host, ws.menu_ui._host,
        ws.menu_ui.about.host, ws.script_console.page._ui, ws.launcher._bpage._ui,
        ws.launcher_layer.bar_zone.engine._ui]:
    _h.ctx
"""

# kalloc_sites' row limit (modmoy_kernel.c, KALLOC_ROWS): a census that long
# may have left sites out.
KMEM_ROWS = 48
# The kinds of PSRAM row only a run holds: each is 0 at a quiescent desk.
RUN_KINDS = ("procs", "elf", "lanes")


def _kpool_define(name):
    with open(os.path.join(ROOT, "native", "moy_kernel", "moy_kernel.h")) as f:
        expr = re.search(r"^#define %s \(?([\du *]+)\)?$" % name, f.read(), re.M).group(1)
    return eval(expr.replace("u", ""))  # digits and `*` alone


def kpool_size(psram_total):
    """The pool's bytes on a board with `psram_total` bytes of PSRAM, as
    moy_kernel_reserve sizes it."""
    share = psram_total // _kpool_define("MOY_KPOOL_SHARE")
    least = _kpool_define("MOY_KPOOL_BYTES")
    return share & ~4095 if share > least else least


def kmem_metrics(read):
    """{name: metric} of a KMEM_READ reply, KiB and counts, information
    only; each None where the board keeps no pool."""
    pool = read[0] if read else None
    size = (pool[2] if len(pool) > 2 else kpool_size(read[2]) if read[2] else None) \
        if pool is not None else None
    return {"kpool size": metric(None if size is None else size / 1024.0, "KiB",
                                 LOWER, n=1, gated=False),
            "kpool high": metric(None if pool is None else pool[0] / 1024.0, "KiB",
                                 LOWER, n=1, gated=False),
            "kpool high less ring": metric(
                pool[3] / 1024.0 if pool is not None and len(pool) > 3 else None, "KiB",
                LOWER, n=1, gated=False),
            "kpool misses": metric(None if pool is None else pool[1], "count",
                                   LOWER, n=1, gated=False)}


def kpool_spare(metrics):
    """(peak, the most it may be) of the pool in KiB: its high water over the
    session, less THE CABLE'S RING (native/moy_kernel/moy_kernel.h), and its
    size with a fifth of the peak to spare; None where either was not read."""
    peak, size = ((metrics.get(k) or {}).get("value")
                  for k in ("kpool high less ring", "kpool size"))
    return None if peak is None or size is None else (peak, size / 1.2)


def census(sites, names):
    """{function: [bytes, blocks, spare bytes]} of kalloc_sites rows, each
    site named by `names` ({ra: function}; the address in hex where it names
    none), the sites of one function summed."""
    out = {}
    for ra, n, blocks, spare in sites:
        name = names.get(ra)
        key = name if name and name != "??" else "%x" % ra
        row = out.setdefault(key, [0, 0, 0])
        row[0] += n
        row[1] += blocks
        row[2] += spare
    return out


def late(read, names):
    """(lost, [(function, bytes, lifetime)]) of a KMEM_READ reply's mark
    table, each block named by `names` ({ra: function}), or None where the
    board has no mark."""
    got = read[3] if read and len(read) > 3 else None
    if got is None:
        return None
    lost, rows = got
    out = []
    for ra, n, life in rows:
        name = names.get(ra)
        out.append((name if name and name != "??" else "%x" % ra, n,
                    LIVES.get(life, str(life))))
    return lost, sorted(out)


def ended_alive(late_rows):
    """The blocks of a mark table's rows whose lifetime says they end (RUN,
    BRIEF): alive at a quiescent desk, each is a run's block that outlived
    it."""
    return [r for r in late_rows if r[2] in ("RUN", "BRIEF")]


# The census sites a residue leaves out, each a growth another rule holds:
# the gc heap's areas are its HEAP row's blocks (tools/patch_gc_ledger.py),
# grown, freed and grown again by the gc's own rule, and their bytes are
# `heap gc held`, whose drift tools/perf_drift.py gates against its allowance.
RESIDUE_RULED = {"gc_try_add_heap": "heap gc held (tools/perf_drift.py)"}


def residue(start, end):
    """The functions whose census bytes, THE SPARE's left out, grew from
    `start` to `end` (a site the start lacks grew from nothing), sorted, less
    RESIDUE_RULED's."""
    def kept(sites, k):
        n, _blocks, spare = sites.get(k) or (0, 0, 0)
        return n - spare
    return sorted(k for k in end
                  if k not in RESIDUE_RULED and kept(end, k) > kept(start, k))


def residue_verdict(found, pinned):
    """(new, gone): the residue sites `found` the pin lacks, and the pinned
    ones it no longer finds, each sorted."""
    return sorted(set(found) - set(pinned)), sorted(set(pinned) - set(found))


# The LEDGER line's figures (dev_channel.ledger_line) the record keeps:
# metric, field, unit, gated. The PSRAM ledger's refusals, cache refusals,
# drops, strays and stale entries (a booked block freed past moy_kfree, its
# address made again) are counts since the session's boot, each gating LOWER
# against the board's history (native/moy_kernel/memory_budget.md section 7).
# Information: the block table's high-water mark, for sizing the table from
# data; the bytes the ledger's caches hold now and THE SPARE ones among them;
# and the gc's growth stall (tools/patch_gc_meters.py), whose total counts
# how often the session made the heap grow, half a millisecond at a time.
# The longest is what a frame can wait for: gate it once ten passes have it.
# PSRAM's free is there too, for the drift adds the spare to it: a cache made or
# dropped between two lines would stand in both or in neither.
LEDGER_FREE = "ledger psram free"
LEDGER_SPEC = (("ledger refused", "refused", "count", True),
               ("ledger cache refusals", "cache_refused", "count", True),
               ("ledger drops", "drops", "count", True),
               ("ledger strays", "strays", "count", True),
               ("ledger stale", "stale", "count", True),
               ("ledger table high", "table_high", "count", False),
               ("ledger caches", "cache_bytes", "KiB", False),
               ("ledger spare", "spare_bytes", "KiB", False),
               ("ledger spare pages", "spare_pages", "KiB", False),
               (LEDGER_FREE, "psram_free", "KiB", False),
               ("gc grow stall", "grow_us", "us", False),
               ("gc grow stall longest", "grow_max_us", "us", False))


def ledger_metrics(line):
    """{name: metric} of a LEDGER line; each None where the build lacks its
    meter (`-`, `LEDGER -`, or no reply)."""
    got = _fields(line, "LEDGER") or {}

    def value(key, unit):
        v = got.get(key)
        return round(v / 1024.0, 2) if unit == "KiB" and v is not None else v
    return {name: metric(value(key, unit), unit, LOWER, n=1, gated=gate)
            for name, key, unit, gate in LEDGER_SPEC}


def boot_anim_metrics(anim):
    """{"boot anim <name>": metric} of the dev channel's start `anim` (its
    own band and floor, BOOT_ANIM_SPEC), each None where none played
    (`anim` None)."""
    out = {}
    for name, key, unit, better, bd, floor in BOOT_ANIM_SPEC:
        v = None if anim is None else anim.get(key)
        m = metric(v, unit, better, [] if v is None else [v])
        m["band"], m["min_move"] = bd, floor
        out["%s %s" % (BOOT_ANIM, name)] = m
    return out


# The SRAM line's parts (runtime/boot/dev_channel.py's SRAM_PARTS) and what
# the heap holds beyond them.
SRAM_PARTS = ("radio", "usb", "audio", "display", "vm", "kernel", "system",
              "unnamed")
SRAM_FIELD = re.compile(r"(\w+)=(\S+)")


def parse_sram(line):
    """The SRAM line as ({field: bytes or None}, [(task, part, bytes)]),
    or None for a line that is not one or a board with none (`SRAM -`)."""
    if not line or not line.startswith("SRAM ") or line.strip() == "SRAM -":
        return None
    fields, tasks = {}, []
    for k, v in SRAM_FIELD.findall(line):
        if k == "tasks":
            for t in v.split(","):
                bits = t.split(":")
                if len(bits) == 3 and bits[2].isdigit():
                    tasks.append((bits[0], bits[1], int(bits[2])))
        elif k == "sites":
            continue                    # code addresses, `tools/board.py BOARD sram`'s
        else:
            fields[k] = None if v == "-" else int(v)
    return fields, tasks


def sram_metrics(line):
    """({name: metric}, tasks) of an SRAM line: each part's internal SRAM
    held, in KiB, under the SRAM band; a part the board lacks is None. With
    them `sram kalloc`, what the kernel's allocator holds, which no part and
    not `unnamed` counts: information, and said (sram_moves) from half a KiB
    on, since it repeats to the byte."""
    got = parse_sram(line)
    if got is None:
        return {}, []
    fields, tasks = got
    out = {}
    for part in SRAM_PARTS:
        v = fields.get(part)
        out["sram %s" % part] = metric(None if v is None else v / 1024.0,
                                       "KiB", LOWER, n=1, sram=True)
    if fields.get("kalloc") is not None:
        m = out["sram kalloc"] = metric(fields["kalloc"] / 1024.0, "KiB", LOWER,
                                        n=1, sram=True, gated=False)
        m["min_move"] = 0.5
    return out, tasks


LOOP_RE = re.compile(r"LOOP n=(\d+) ms=([\d.]+)")


def pair_loop(lines):
    """Each PERF line among `lines` parsed, with `loop_ms` -- the LOOP line
    the kernel writes after it for the same period: the mean work of a loop
    frame, the pacing sleep left out, in tenths of a ms -- or None where no
    LOOP line followed before the next PERF."""
    from runtime.perf_line import parse_perf
    out = []
    for ln in lines:
        p = parse_perf(ln)
        if p is not None:
            p["loop_ms"] = None
            out.append(p)
            continue
        m = LOOP_RE.search(ln)
        if m and out and out[-1]["loop_ms"] is None:
            out[-1]["loop_ms"] = float(m.group(2))
    return out


def loop_ms(s):
    """A sample's mean loop-frame work in ms: LOOP's, else PERF's `busy=`
    (whole ms)."""
    v = s.get("loop_ms")
    if v is None:
        v = s.get("busy")
    return v if isinstance(v, (int, float)) else None


def spins(s):
    """Whether the sample's loop spun between drawn frames instead of
    sleeping: a run in the kernel's front loops thousands of times a second
    with no pacing sleep, and LOOP's mean is then the spin's."""
    f = s.get("fps")
    return bool(f) and f[1] > SPIN_RATIO * max(f[0], 1.0)


def frame_ms(s):
    """The work behind one DRAWN frame in a sample, in ms: the loop frames'
    mean work times the loop frames a drawn frame took (a paced cart's
    tick-only frames and a game's divisor included). None for a sample that
    drew nothing or whose loop spun."""
    v = loop_ms(s)
    f = s.get("fps")
    if v is None or not f or not f[0] or spins(s):
        return None
    return v * f[1] / f[0]


def perf_metrics(samples, prefix):
    """{name: metric} of PERF samples: drawn fps and ms per drawn frame, the
    latter the samples' work over their drawn frames, so a cart whose cost
    varies across the span reads the frame its fps over that span implies."""
    fps = [s["fps"][0] for s in samples if s.get("fps")]
    pairs = [(v, s["fps"][0]) for s, v in zip(samples, map(frame_ms, samples))
             if v is not None]
    ms = [v for v, _ in pairs]
    drawn = sum(d for _, d in pairs)
    return {
        "%s fps" % prefix: metric(statistics.median(fps) if fps else None,
                                  "fps", HIGHER, fps),
        "%s frame" % prefix: metric(
            sum(v * d for v, d in pairs) / drawn if pairs else None,
            "ms", LOWER, ms),
    }


class Stage:
    """One board's measurement over an attached P4Board `b`."""

    def __init__(self, b, name, board_dir, log=print):
        self.b = b
        self.name = name
        self.board_dir = board_dir
        self.log = log
        self.metrics = {}
        self.errors = {}
        self.phases = {}
        self.conditions = {}
        self.sites, self.sites_named = None, False
        self.late = None
        self._wall = None          # the moving wallpaper put away (`still_desk`)

    def _phase(self, label, fn):
        """`fn` run as phase `label`: its failure is the phase's error (one
        taken again that measures clears it)."""
        t = time.monotonic()
        self.errors.pop(label, None)
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 -- one phase's failure is its row
            self.errors[label] = str(exc).splitlines()[0][:160] if str(exc) else repr(exc)
            self.log("%s: %s" % (label, self.errors[label]))
        self.phases[label] = round(time.monotonic() - t, 1)

    def diag(self, on):
        import p4_perf
        p4_perf.set_diag(self.b, on)

    def perf_samples(self, cart, n=PERF_SAMPLES, since=None, until=None,
                     timeout=None):
        """PERF samples (pair_loop's, LOOP's work beside each) naming `cart`
        (None: the desk) seen after `since`, waiting for n+1 of them and
        their LOOP lines and dropping the first, which straddles the switch
        that armed the line."""
        from runtime.perf_line import slug
        b = self.b
        want = None if cart is None else slug(cart)
        n0 = len(b.lines) if since is None else since
        end = time.monotonic() + (timeout or (n + 2) * 2.5 + 2.0)

        def got():
            lines = b.lines[n0:until] if until is not None else b.lines[n0:]
            return [p for p in pair_loop(lines) if p.get("cart") == want]
        while until is None and time.monotonic() < end:
            have = got()
            if len(have) >= n + 1 and have[n]["loop_ms"] is not None:
                break
            b.drain(0.5)
        return got()[1:]

    # -- phases ----------------------------------------------------------

    def boot_anim(self):
        """The boot animation the board's boot played (boot_anim_metrics),
        read only while the VM is the boot's: a VM started again since (a
        soft reset) is no boot to read, and fails the phase. The desk answers
        before the animation has played its length (a T-Deck's desk is up in
        less), so one still playing is waited for, up to BOOT_ANIM_WAIT_S
        from the first reading: one that has not handed back by then fails
        the phase. Where none played, why is the condition `boot_anim`."""
        b = self.b
        end = time.monotonic() + BOOT_ANIM_WAIT_S
        while True:
            start = b.state(keys=["start"]).get("start")
            if start is None:
                raise RuntimeError("no kernel start: a tier without the kernel")
            if start.get("kind") != "boot":
                raise RuntimeError("not at a boot: the VM started again since it "
                                   "(start %r)" % start.get("kind"))
            anim = start.get("anim")
            if anim is None or anim.get("done") or time.monotonic() >= end:
                break
            b.drain(0.5)
        if anim is not None and not anim.get("done"):
            raise RuntimeError("the boot animation has not handed back: %r" % (anim,))
        self.metrics.update(boot_anim_metrics(anim))
        if anim is None:
            kept = b.pyval("getattr(__import__('moy_kernel'), 'boot_anim', "
                           "lambda: None)()", timeout=10)
            self.conditions["boot_anim"] = (
                "none played: Settings' Boot animation is off" if kept is False
                else "none played: an image without it, or no memory for its band")
        else:
            self.conditions["boot_anim"] = {k: anim.get(k) for k in (
                "frames", "played_ms", "gap_at_ms", "owed", "chime", "fails",
                "lit_ms")}

    @contextlib.contextmanager
    def still_desk(self):
        """The desk with a wallpaper that stands still: one that moves paints
        an idle desk because it is meant to, so what an idle desk's reading
        asks is asked under the theme's own, and the board's put back after."""
        b = self.b
        had = b.pyval(MOVING_WALLPAPER, timeout=10.0, strict=True)
        if had is None:
            yield
            return
        self.conditions["desk_idle_without"] = had
        put = "ws.look.select_wallpaper(%r, persist=False)\nws.mark_dirty()"
        b.pyexec(put % None, strict=True)
        b.drain(2.0)
        try:
            yield
        finally:
            b.pyexec(put % had, strict=True)
            b.drain(2.0)

    def desk_idle(self):
        b = self.b
        with self.still_desk():
            b.pyexec("import gc\ngc.collect()", strict=True)
            b.drain(1.0)
            reads = [b.pyval(IDLE_READ, timeout=10.0, strict=True)]
            for _ in range(int(round(IDLE_SECS / 2.0))):
                b.drain(2.0)
                reads.append(b.pyval(IDLE_READ, timeout=10.0, strict=True))
        self.metrics.update(idle_metrics(reads))

    def heap(self):
        line = self.b.cmd("heapcaps", wait_for="HEAPCAPS", timeout=20.0)
        if line is None:
            raise RuntimeError("no HEAPCAPS reply")
        self.metrics.update(heap_metrics(line))

    def sram(self):
        """The SRAM line's parts (an image without the word answers
        nothing, and its parts are absent)."""
        line = self.b.cmd("sram", wait_for="SRAM", timeout=20.0)
        got, tasks = sram_metrics(line)
        if not got:
            raise RuntimeError("no SRAM reply: an image without the word")
        self.metrics.update(got)
        self.conditions["sram_tasks"] = tasks

    def session_sram(self):
        """{name: metric} internal SRAM's free, largest and parts once the
        speaker is up, where the board has one: the drift's start. The first
        sound starts it, any tap is one, and it stays for the board's life
        (native/moy_audio/moy_aud_out.c, LAZY), so what a session ends short
        of this reading by, something else kept."""
        b = self.b
        b.pyval("__import__('moy_audio').start()[0]", timeout=20.0)     # None: no speaker
        got = heap_metrics(b.cmd("heapcaps", wait_for="HEAPCAPS", timeout=20.0))
        out = {k: got[k] for k in ("heap sram free", "heap sram largest")}
        out.update(sram_metrics(b.cmd("sram", wait_for="SRAM", timeout=20.0))[0])
        return out

    def session_pages(self):
        """{name: metric} the heaps and PSRAM's owners once every page that
        stands at the boot has the context its first frame makes (PAGES),
        with the census by function taken again: the drift's start. A context
        is made once and stays, so what a session ends short of this reading
        by, something else kept."""
        b = self.b
        b.pyexec(PAGES, strict=True)
        b.pyexec("import gc\ngc.collect()", strict=True)
        got = heap_metrics(b.cmd("heapcaps", wait_for="HEAPCAPS", timeout=20.0))
        out = {k: m for k, m in got.items() if not k.startswith("heap sram")}
        out.update(owners_metrics(b.cmd("owners", wait_for="OWNERS", timeout=20.0)))
        out.update(ledger_metrics(b.cmd("ledger", wait_for="LEDGER", timeout=20.0)))
        read = dict(self.metrics)
        self.kmem()                     # its census; its figures stay the probe's
        self.metrics = read
        return out

    def room(self):
        """The ROOM line: each heap's room (ROOM_SPEC), None where a heap
        or the word is absent."""
        self.metrics.update(room_metrics(
            self.b.cmd("room", wait_for="ROOM", timeout=20.0)))

    def room_dropped(self):
        """ROOM_DROPPED, THE ROOM A LOAD FINDS: the last thing read of a
        session, for it drops the caches the desk draws with."""
        with caches_dropped(self.b):
            line = self.b.cmd("room", wait_for="ROOM", timeout=20.0)
        m = self.metrics[ROOM_DROPPED] = room_metrics(line)["heap psram room"]
        m["over"] = ROOM_OVER.get(self.name, 1)

    def code(self):
        """The CODE line: the code area's figures, None where it has none."""
        self.metrics.update(code_metrics(
            self.b.cmd("code", wait_for="CODE", timeout=20.0)))

    def owners(self):
        """The OWNERS line: the Lua heap and the buffers."""
        self.metrics.update(owners_metrics(
            self.b.cmd("owners", wait_for="OWNERS", timeout=20.0)))

    def kmem(self):
        """THE REGION: the pool's figures (kmem_metrics), and the PSRAM
        census by function as `sites` (None where the board keeps no table),
        `sites_named` whether the board's built image named them. Read once
        the desk has warmed its covers (COVERS_WARM): the cover cache's files
        are BUFS blocks (mem_buf), and a census taken while the boot's or a
        rescan's warm still runs lacks the files it loads next, which the
        next census then names as a session's residue."""
        import prof_sample
        b = self.b
        covers_warmed(self.b)
        got = b.pyval(KMEM_READ, timeout=30.0, strict=True)
        self.metrics.update(kmem_metrics(got))
        rows = got[1] if got else None
        lates = (got[3][1] if got and len(got) > 3 and got[3] else [])
        names, why = prof_sample.site_names(self.board_dir,
                                            [r[0] for r in (rows or [])] + [r[0] for r in lates])
        self.late = late(got, names)
        if rows is None:
            self.sites, self.sites_named = None, False
            return
        self.sites, self.sites_named = census(rows, names), not why
        self.conditions["kmem rows"] = len(rows)
        if why:
            self.conditions["kmem symbols"] = why

    def ledger(self):
        """The LEDGER line: the PSRAM ledger's counts and the growth stall."""
        self.metrics.update(ledger_metrics(
            self.b.cmd("ledger", wait_for="LEDGER", timeout=20.0)))

    def memory(self):
        """{name: metric} of the memory the cycle holds (perf_drift.CYCLE):
        the heaps after a collect, internal SRAM by part, the owners and
        PSRAM by kind, and the code area, read at the idle desk. PSRAM's
        free counts THE SPARE as free, both off one LEDGER line: a small
        console's home lets its kept frame go under a cart and makes it
        again a moment after the close, so a read falls before that or
        after it. The shelf's cover cache (the OWNERS line's `covers`)
        is taken out of both figures it sits in, the buffers and PSRAM's
        free: a push's store rescan empties that cache and the desk refills
        it, bounded, across the opens, which no cart left behind. A reply
        missing is a failure: a cycle with nothing to compare measured
        nothing."""
        b = self.b
        out = {}
        lines = {}
        for word, parse in (("heapcaps", heap_metrics), ("owners", owners_metrics),
                            ("code", code_metrics)):
            line = lines[word] = b.cmd(word, wait_for=word.upper(), timeout=20.0)
            if line is None:
                raise RuntimeError("no %s reply" % word.upper())
            out.update(parse(line))
        out.update(sram_metrics(b.cmd("sram", wait_for="SRAM", timeout=20.0))[0])
        led = _fields(b.cmd("ledger", wait_for="LEDGER", timeout=20.0), "LEDGER") or {}
        if led.get("psram_free") is not None:
            out["heap psram free"] = metric(
                spared(led["psram_free"] / 1024.0, (led.get("spare_bytes") or 0) / 1024.0),
                "KiB", HIGHER, n=1)
        covers = (_fields(lines["owners"], "OWNERS") or {}).get("covers")
        if covers is not None:
            for name, sign, better in (("psram buffers", -1, LOWER),
                                       ("heap psram free", 1, HIGHER)):
                m = out.get(name)
                if m and m.get("value") is not None:
                    out[name] = metric(round(m["value"] + sign * covers / 1024.0, 2),
                                       "KiB", better, n=1)
        return out

    def open_close(self, title, secs=CYCLE_SECS):
        """`title` run from the launcher, played `secs`, and left: one open
        and close as a person makes it."""
        import p4_perf
        b = self.b
        line = b.cmd("run %s" % title, wait_for="REMOTE run", timeout=20.0)
        if line is None:
            raise RuntimeError("board never acknowledged `run %s`" % title)
        if "no cart match" in line:
            raise RuntimeError("%s is not on this board's shelf" % title)
        running = line.split("REMOTE run ", 1)[-1].strip() or title
        try:
            for button in p4_perf.TITLE_START.get(running, ()):
                p4_perf.press(b, button)
            b.drain(secs)
            p4_perf._check_ran(b, running)
        finally:
            b.leave_cart()

    def cycle(self, runtime, title, n=CYCLES):
        """`title` opened and closed once to warm what a first open makes for
        good (its code installed, a cover decoded), then the memory read,
        and the cart opened and closed `n` times, the memory read after
        each: each figure's leak is a `leak <runtime> ` metric
        (perf_drift.CYCLE), and each past what the cycle allows is the
        condition `cycle_over[runtime]`, which the check fails on, with its
        reads in `cycle_trace[runtime]`."""
        import perf_drift
        self.open_close(title)
        reads = [self.memory()]
        for i in range(n):
            self.open_close(title)
            if i == n - 1:
                self.b.drain(CYCLE_REST_SECS)
            reads.append(self.memory())
        self.metrics.update(perf_drift.cycle_metrics(runtime, reads))
        self.log("%s cycle (%s, %d): %s" % (runtime, title, n, ", ".join(
            "%s %+.1f" % (k, v) for k, v in perf_drift.cycle_moves(reads).items()
            if v is not None)))
        self.conditions.setdefault("cycles", {})[runtime] = {"title": title, "n": n}
        over = perf_drift.cycle_over(reads)
        kept = self.conditions.setdefault("cycle_over", {})
        trace = self.conditions.setdefault("cycle_trace", {})
        kept.pop(runtime, None)
        trace.pop(runtime, None)
        if over:
            kept[runtime] = over
            trace[runtime] = perf_drift.cycle_trace(reads, [o[0] for o in over])

    def cycle_absent(self, runtime, why):
        """The runtime's cycle metrics, each None: a tier this board lacks
        (or cannot run here) measured nothing, never 0."""
        import perf_drift
        self.metrics.update(perf_drift.cycle_metrics(runtime, []))
        self.conditions.setdefault("cycle_absent", {})[runtime] = why

    def cycle_compiled(self):
        """The compiled cart's cycle: Jet Teapot built for this chip, pushed,
        cycled and removed."""
        from tools import board_config, jet_cart, wasm_module
        if wasm_module.signing_key() is None:
            return self.cycle_absent("wasm", NO_KEY)
        chip = board_config.load(self.board_dir)["board"]["chip"]
        work = tempfile.mkdtemp(prefix="moy_cycle_jet_")
        try:
            self._cycle_pushed("wasm", COMPILED, COMPILED_FOLDER,
                               jet_cart.build(work, chips=(chip,)))
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def cycle_native(self):
        """The native (ELF) cart's cycle: the SDK's game fixture built for
        this chip and signed, pushed, cycled and removed."""
        from tools import board_config, elf_cart, wasm_module
        chip = board_config.load(self.board_dir)["board"]["chip"]
        if wasm_module.signing_key() is None:
            return self.cycle_absent("elf", NO_KEY)
        if not elf_cart.available(chip):
            return self.cycle_absent("elf", "no %s toolchain for native modules" % chip)
        work = tempfile.mkdtemp(prefix="moy_cycle_elf_")
        try:
            out = os.path.join(work, NATIVE_FOLDER)
            elf_cart.build(os.path.join(ROOT, "tests", "fixtures", "elf", NATIVE_FOLDER),
                           out, [chip], signed=True)
            self._cycle_pushed("elf", NATIVE, NATIVE_FOLDER, out)
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _cycle_pushed(self, runtime, title, folder, local):
        """`title` pushed from `local` as `folder`, cycled and removed; a
        store without the room for it (a card board on its internal store)
        cycles nothing, and the condition `cycle_absent` says what it needs
        and what the store has free."""
        import push_cart
        try:
            fresh = push_cart.push_folder(self.b, self.board_dir, local, folder)
        except push_cart.StoreFull as exc:
            return self.cycle_absent(runtime, "the store has no room for %s: %s"
                                     % (title, exc))
        try:
            self.cycle(runtime, title)
        finally:
            if fresh:
                push_cart.drop_folders(self.b, [folder])

    def desk_loop(self):
        """The idle desk's loop frame: it may draw nothing, so its cost is
        the mean work of a loop frame, not of a drawn one."""
        with self.still_desk():
            n0 = len(self.b.lines)
            self.diag(True)
            try:
                ms = [v for v in map(loop_ms, self.perf_samples(None, since=n0))
                      if v is not None]
            finally:
                self.diag(False)
        self.metrics["desk idle loop"] = metric(
            statistics.median(ms) if ms else None, "ms", LOWER, ms)

    def climb(self, title):
        """`title`'s frame early and late in one run (CLIMB_SPANS): the
        median of each span and what the late one costs more, as "`title`
        climb". Its own check holds it (tests/glass/test_perf.py), not the
        board's history."""
        import p4_perf
        b = self.b
        b.leave_cart()
        line = b.cmd("run %s" % title, wait_for="REMOTE run", timeout=20.0)
        if line is None or "no cart match" in line:
            raise RuntimeError("not on this board's shelf")
        b.drain(1.0)
        b.pyexec(_CLIMB, strict=True)
        b.pyval("ws._g['_climb_on']()", timeout=20, strict=True)
        b.drain(CLIMB_SPANS[1][1] / 1000.0 + 0.5)
        early, late = b.pyval("ws._g['_climb_off']()", timeout=20, strict=True)
        p4_perf._check_ran(b, title)
        if min(len(early), len(late)) < 30:
            raise RuntimeError("%d and %d frames drawn: not measured" % (len(early), len(late)))
        spans = [statistics.median(v) / 1000.0 for v in (early, late)]
        self.metrics["%s climb" % title] = metric(
            spans[1] - spans[0], "ms", LOWER, spans, n=len(early) + len(late), gated=False)

    def drag(self):
        b = self.b
        st = b.state()
        opened = not [k for k in st.get("order") or () if k != "desktop"]
        if opened:
            b.open("settings")
            b.drain(2.0)
        try:
            self._drag("window drag")
        finally:
            if opened:
                # the window this drag opened closes as its title strip's X
                # would: a second `open settings` brings it forward instead
                b.pyval("ws.wm.close_window_kind('settings')", timeout=10)
                b.drain(1.0)

    def _drag(self, name, cart=None):
        """The top window, `cart`'s where it is an app's, dragged by its title
        strip: `name` fps and frame."""
        b = self.b
        self.diag(True)
        try:
            n0 = len(b.lines)
            line = b.cmd("drag %d 6" % DRAG_FRAMES, wait_for="REMOTE drag ",
                         timeout=15.0)
            if line is None or "no window" in line or "no kernel" in line:
                raise RuntimeError("the drag verb declined: %r" % (line,))
            if b.wait_line("drag done", 90.0) is None:
                raise RuntimeError("the drag never finished")
            done = len(b.lines)
            samples = self.perf_samples(cart, since=n0, until=done)
            got = perf_metrics(samples, name)
            fps = got[name + " fps"]["value"]
            if not fps:
                # Every drag frame moves the window: a drag that drew nothing
                # measured nothing, and 0 is no rate of it.
                raise RuntimeError(
                    "the drag drew no frame (drawn fps %s over %d PERF samples)"
                    % (got[name + " fps"]["samples"], len(samples)))
            self.metrics.update(got)
            b.drain(0.5)
        finally:
            self.diag(False)

    def modal_open(self):
        """The system menu opened over the idle desk, MODAL_OPENS times, and
        closed after each once it has settled: `modal open frame` and
        `modal close frame`, the median wall time of the frame that first
        draws it and of the frame that first draws the desk back."""
        b = self.b
        opens, closes = [], []
        try:
            for _ in range(MODAL_OPENS):
                opens.append(self._modal_frame())
                b.drain(1.0)
                closes.append(self._modal_frame())
                b.drain(1.0)
        finally:
            b.pyexec("try:\n    del ws.frame\nexcept AttributeError:\n    pass\n"
                     "if ws.sysmenu.open:\n    ws.toggle_sysmenu()", timeout=10)
        self.metrics["modal open frame"] = metric(statistics.median(opens), "ms", LOWER,
                                                  opens)
        self.metrics["modal close frame"] = metric(statistics.median(closes), "ms", LOWER,
                                                   closes)

    def tree_pages(self):
        """The UI tree's targets (#352): `tree page open`, the median ms of
        the first frame of Settings opened over the idle desk; `press to
        glass`, from the frame that takes a press on its Time zone row to the
        end of the frame that first shows that page; `mixed rows scroll
        frame`, the median ms of the painted frames of Mixed Rows dragged and
        coasting TREE_SCROLLS times, a settings page's rows on a page of the
        pass's own, so no console page's redesign moves the number, and
        `mixed rows drag fps` and `frame`, its window of one size dragged;
        `time zone scroll frame`, the longest list inside Settings scrolled
        the same way, as a person has it; and Long
        List's thousand rows scrolled the same way once,
        `long list scroll frame` and `long list handler runs`, the engine's
        own count over the scroll (none is owed: its frames are the
        engine's), which must have counted the app's opening."""
        b = self.b
        # the phase's functions live in the console's namespace for the rest
        # of the session: made after a collect, they land at the foot of the
        # gc heap's free space, not inside the run the end probe reads
        b.pyval("__import__('gc').collect() or 1")
        self._gx(_TREE, strict=True)
        opens = []
        try:
            for _ in range(TREE_OPENS):
                self._gx("_tp_on()\nws.open_settings()", strict=True)
                b.drain(1.5)
                got = self._gv("ws._tp[:1]")
                self._gx("_tp_off()\n_tp_close()")
                b.drain(1.0)
                if got:
                    opens.append(got[0][0] / 1000.0)
            self.metrics["tree page open"] = metric(statistics.median(opens) if opens else None, "ms",
                                                    LOWER, opens)
            self.metrics["press to glass"] = metric(self._press_to_glass(), "ms", LOWER)
            self._gx("ws.settings_layer.open_page(%r)" % LONG_PAGE, strict=True)
            b.drain(1.5)
            self._scrolls("settings", "time zone scroll frame")
        finally:
            self._gx("_tp_off()\n_tp_close()")
            b.drain(1.0)
        self._fixture_app(MIXED_ROWS_DIR, self._mixed_rows)
        self._fixture_app(LONG_LIST_DIR, self._long_list)

    def _fixture_app(self, path, measure):
        """`measure()` with the app in folder `path` on the board: pushed
        where it was not there, and taken off again."""
        import push_cart
        b = self.b
        folder = os.path.basename(path)
        pushed = push_cart.push_folder(b, self.board_dir, path, folder)
        try:
            measure()
        finally:
            self._gx("_tp_off()")
            if b.state().get("cart"):
                b.leave_cart()
            if pushed:
                push_cart.drop_folders(b, [folder])

    def _tree_scroll(self, kind):
        """The page in window `kind` (the console's content where none is)
        dragged up half its height and left to coast: each painted frame's ms."""
        b = self.b
        x, y, w, h = self._gv("_tp_rect(%r)" % kind, strict=True)
        self._gx("_tp_on()", strict=True)
        b.swipe(x + w // 2, y + h * 4 // 5, x + w // 2, y + h * 3 // 10, frames=TREE_SWIPE)
        b.drain(2.0)
        got = self._gv("ws._tp[:]") or []
        self._gx("_tp_off()")
        return [t[0] / 1000.0 for t in got]

    def _scrolls(self, kind, name):
        """TREE_SCROLLS of them, each put back before the next: `name`, their
        painted frames' median ms."""
        b = self.b
        x, y, w, h = self._gv("_tp_rect(%r)" % kind, strict=True)
        frames = []
        for _ in range(TREE_SCROLLS):
            frames += self._tree_scroll(kind)
            b.swipe(x + w // 2, y + h * 3 // 10, x + w // 2, y + h * 4 // 5, frames=TREE_SWIPE)
            b.drain(1.5)
        self.metrics[name] = metric(statistics.median(frames) if frames else None, "ms", LOWER, frames)

    def _press_to_glass(self):
        b = self.b
        self._gx("_tp_close()\nws.open_settings()\nws.settings_layer.show_row('tz')", strict=True)
        b.drain(2.0)
        box = self._gv("ws.settings_layer._host.box('tz')")
        # the box is on the page's canvas: a window's content, or the glass
        x, y = self._gv("_tp_rect('settings')[:2] if 'settings' in "
                        "getattr(ws.wm, 'windows', {}) else (0, 0)", strict=True)
        if not box or box[3] <= 0:
            raise RuntimeError("Settings drew no Time zone row to press")
        self._gx("_tp_on()", strict=True)
        b.tap(x + box[0] + box[2] // 3, y + box[1] + box[3] // 2, settle=1.5)
        got = self._gv("(ws._tp_down, [t[1] for t in ws._tp if t[2] == 'tz'][:1])")
        self._gx("_tp_off()\nws.settings_layer.back()")
        b.drain(1.0)
        if not got or got[0] is None or not got[1]:
            raise RuntimeError("the press on Time zone never showed its page: %r" % (got,))
        return (got[1][0] - got[0]) / 1000.0

    def _open_app(self, title):
        """The app `title` opened from the shelf; the window it shows in, None
        where the console has no windows."""
        if not self._gv("bool([c for c in ws.carts.all if c.get('title') == %r])" % title):
            raise RuntimeError("%s is not on the board" % title)
        self._gx("ws.open([c for c in ws.carts.all if c.get('title') == %r][0])" % title, strict=True)
        self.b.drain(3.0)
        return "desktop" if self.windowed else None

    def _mixed_rows(self):
        kind = self._open_app(MIXED_ROWS)
        if self.windowed:
            self._gx("ws.wm.resize_window(ws.wm.windows[%r], %d, %d)" % ((kind,) + MIXED_WINDOW), strict=True)
            self.b.drain(1.0)
        self._scrolls(kind, "mixed rows scroll frame")
        if self.windowed:
            self._drag("mixed rows drag", MIXED_ROWS)

    def _long_list(self):
        kind = self._open_app(LONG_LIST)
        opened = self._gv("_tp_runs()", strict=True)
        if not opened:
            raise RuntimeError("the engine counted no run of the app's `opened` hook: its count is not the handlers'")
        frames = self._tree_scroll(kind)
        runs = self._gv("_tp_runs()", strict=True) - opened
        self.metrics["long list scroll frame"] = metric(
            statistics.median(frames) if frames else None, "ms", LOWER, frames)
        self.metrics["long list handler runs"] = metric(runs, "count", LOWER)

    def _gx(self, code, strict=False):
        """Statements run on the console in its shared namespace (ws._g)."""
        return self.b.pyexec("exec(%r, ws._g)" % code, timeout=20, strict=strict)

    def _gv(self, expr, strict=False):
        """An expression's value on the console, read in ws._g."""
        return self.b.pyval("eval(%r, ws._g)" % expr, timeout=20, strict=strict)

    def _modal_frame(self):
        """The system menu toggled (`_MODAL_ARM`): the ms of the next frame."""
        b = self.b
        b.pyexec(_MODAL_ARM, timeout=10, strict=True)
        for _ in range(20):
            b.drain(0.25)
            us = b.pyval("ws._modal_us", timeout=10)
            if us is not None:
                return us / 1000.0
        raise RuntimeError("the system menu's frame never drew")

    def cart(self, title, label=None, samples=PERF_SAMPLES, tier=None,
             ready=None, split=False, start=None, done=None):
        self._cart(title, label, samples, tier, ready, split, start, done)

    def _cart(self, title, label, n, tier=None, ready=None, split=False,
              start=None, done=None):
        import p4_perf
        b = self.b
        label = label or title
        try:
            r = p4_perf.measure(b, title, FPS_SECS, lambda *x: None,
                                settle=SETTLE_SECS, ready=ready, start=start)
            if r is None:
                raise RuntimeError("not on this board's shelf")
            if r["title"] != title:
                raise RuntimeError("`run %s` started %s" % (title, r["title"]))
            if r.get("linked") is not None:
                # A second console in the same two-player cart made it a
                # match on the shared tick: the match's numbers, not the cart's.
                raise RuntimeError("LINKED: a peer made it a match (net=%.0f), "
                                   "not measured" % r["linked"])
            if tier is not None:
                # the module the run picked, still running: a run that fell to
                # another tier, or whose game ended, is not the metric's
                ran = b.pyval("(ws.run.player.verdict or ('',))[0] if ws.run.player "
                              "and ws.run.player.cart_error is None else None", timeout=10)
                if ran != tier:
                    raise RuntimeError("ran on %r, not %r: not measured" % (ran, tier))
            fps = self._windows(r)
            self.metrics["%s fps" % label] = metric(r["fps"], "fps", HIGHER,
                                                    fps, n=r["n"])
            n0 = len(b.lines)
            self.diag(True)
            try:
                samples = self.perf_samples(r["title"], n=n, since=n0)
            finally:
                self.diag(False)
            spun = bool(samples) and all(spins(s) for s in samples)
            if not spun:
                self.metrics["%s frame" % label] = perf_metrics(samples, label)[
                    "%s frame" % label]
            if split:
                # where the frame went: PERF's phase ms, each a median
                self.conditions.setdefault("split", {})[label] = {
                    k: p4_perf._median(s.get(k) for s in samples)
                    for k in SPLIT}
            if spun:
                self.errors["%s frame" % label] = (
                    "the loop spins between drawn frames (%d loop frames a "
                    "second): no frame cost to read off LOOP"
                    % samples[-1]["fps"][1])
            if done is not None:
                done()                  # measured, and still running
        finally:
            b.leave_cart()

    @staticmethod
    def _windows(r):
        """The window fps a p4_perf result carries, else its median alone."""
        return r.get("windows") or [r["fps"]]

    def compiled(self):
        """Jet Teapot: built for this chip, pushed, measured uncapped, and
        where the SDK builds its native module (NATIVE_CHIPS), built with it
        too and measured on it; removed. A run that named no OTA signing key
        measures neither, and the condition `compiled_absent` says so: an
        unsigned module never runs in place, so its rate is another's."""
        from tools import board_config, jet_cart, wasm_module
        if wasm_module.signing_key() is None:
            self.conditions["compiled_absent"] = NO_KEY
            self.log("%s: %s" % (COMPILED, NO_KEY))
            return
        chip = board_config.load(self.board_dir)["board"]["chip"]
        work = tempfile.mkdtemp(prefix="moy_perf_jet_")
        try:
            local = jet_cart.build(os.path.join(work, "wasm"), chips=(chip,))
            dual = (jet_cart.build(os.path.join(work, "native"), chips=(chip,),
                                   native=(chip,))
                    if chip in NATIVE_CHIPS else None)
            self._compiled(local, dual)
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _compiled(self, local, dual=None):
        """The cart `local` pushed and run uncapped on its wasm module ("Jet
        Teapot uncapped"); then the cart `dual`, which carries the native
        module too, pushed over it and run on that module, its consent's
        full_access turned on ("Jet Teapot native uncapped"). The consent
        records go back as they were (push_cart.consent_give_back), and the
        folder goes where the push made it."""
        import push_cart
        b = self.b
        consent = push_cart.consent_take(b) if dual else None
        t = time.monotonic()
        fresh = push_cart.push_folder(b, self.board_dir, local, COMPILED_FOLDER)
        self.phases["compiled push"] = round(time.monotonic() - t, 1)
        uncap_was = bool(b.pyval("getattr(ws, 'uncap', False)", timeout=10))
        try:
            b.cmd("uncap 1", wait_for="REMOTE uncap")
            self.cart(COMPILED, "%s uncapped" % COMPILED, COMPILED_SAMPLES)
            if dual:
                push_cart.push_folder(b, self.board_dir, dual, COMPILED_FOLDER)
                b.pyval(COMPILED_OPT, timeout=10)
                self.cart(COMPILED, "%s native uncapped" % COMPILED, COMPILED_SAMPLES,
                          tier="elf")
        finally:
            b.cmd("uncap %d" % uncap_was, wait_for="REMOTE uncap")
            if fresh:
                push_cart.drop_folders(b, [COMPILED_FOLDER])
            if dual:
                push_cart.consent_give_back(b, consent)

    # -- the Retro bench ---------------------------------------------------

    def retro_absent(self):
        """tools/retro_bench.py's BENCH entries this board's chip runs from
        this checkout; each one absent (no module for the chip, no ROM, no
        native tier) has no metrics, and the condition `retro_absent` names
        why."""
        import retro_bench
        from tools import board_config
        chip = board_config.load(self.board_dir)["board"]["chip"]
        run = []
        for e in retro_bench.BENCH:
            why = retro_bench.absent(e, chip) if chip in NATIVE_CHIPS else (
                "no native tier on %s" % chip)
            if why is None:
                run.append(e)
            else:
                self.conditions.setdefault("retro_absent", {})[e["system"]] = why
        return run

    def warm_memory(self):
        """`memory` once the covers are warm: read sooner after a rescan, the
        half-filled cover cache reads as memory a run kept."""
        covers_warmed(self.b)
        return self.memory()

    def retro_memory(self, before):
        """The memory at the idle desk (`warm_memory`) against `before`, read
        before the bench: the condition `retro_memory`, what moved."""
        after = self.warm_memory()
        self.conditions["retro_memory"] = {
            k: round(after[k]["value"] - m["value"], 2) for k, m in before.items()
            if k in after and isinstance(m.get("value"), (int, float))
            and isinstance(after[k].get("value"), (int, float))
            and after[k]["value"] != m["value"]}

    def retro(self, entry):
        """One system of the Retro bench (tools/retro_bench.py): Retro
        pushed with that system's module for the board's chip, its full
        access and Roms grant consented, the ROM put in `Roms/` and opened
        as Files opens it, measured as a roster cart on the native tier
        (`retro <system> fps`, `retro <system> frame`), and the ROM, the
        cart and the consent taken back off."""
        import push_cart
        import retro_bench
        from tools import board_config
        b = self.b
        chip = board_config.load(self.board_dir)["board"]["chip"]
        work = tempfile.mkdtemp(prefix="moy_retro_bench_")
        consent = push_cart.consent_take(b)
        fresh = False
        try:
            local = os.path.join(work, retro_bench.FOLDER)
            os.makedirs(local)
            for name, path in retro_bench.cart_files(chip, [entry]).items():
                shutil.copy(path, os.path.join(local, name))
            t = time.monotonic()
            fresh = push_cart.push_folder(b, self.board_dir, local, retro_bench.FOLDER)
            self.phases["%s push" % retro_bench.label(entry)] = round(time.monotonic() - t, 1)
            b.pyval(RETRO_OPT % retro_bench.FOLDER, timeout=10)
            self._retro(entry)
        finally:
            if fresh:
                push_cart.drop_folders(b, [retro_bench.FOLDER])
            push_cart.consent_give_back(b, consent)
            shutil.rmtree(work, ignore_errors=True)

    def _retro(self, entry):
        """One system: its ROM put in `Roms/`, opened as Files opens it,
        measured on the native tier, and taken off again."""
        import p4_perf
        import push_cart
        import retro_bench
        from tools import board_config
        b = self.b
        root = str(b.pyval("__import__('moy_store_base').files_root(str(ws.carts_root))",
                           timeout=20, strict=True)).rstrip("/")
        folder = root + "/Roms/" + entry["folder"]
        rom = "zbench." + entry["rom"]          # a name only the bench gives: it goes after
        dst = folder + "/" + rom
        link = push_cart.raw_link(b, board_config.load(self.board_dir)["serial"])
        b.pyval("ws._g['_mkdirs'](%r)" % ([root + "/Roms", folder],), timeout=30, strict=True)
        push_cart.push_file_raw(b, retro_bench.rom(entry), dst, link)
        item = "Roms/%s/%s" % (entry["folder"], rom)

        def start(board):
            ok = board.pyval(RETRO_OPEN % item, timeout=20)
            if not ok:
                raise RuntimeError("no app opened %s" % item)
            board.drain(2.0)

        def ready(board, running):
            for button in entry["press"]:
                p4_perf.press(board, button)
        try:
            self.cart(retro_bench.TITLE, retro_bench.label(entry), tier="elf",
                      ready=ready, split=True, start=start)
        finally:
            b.leave_cart()
            b.pyval("ws._g['_drop'](%r)" % dst, timeout=30)

    # -- the PICO-8 bench --------------------------------------------------

    def p8_bench(self, entry):
        """One cart of the PICO-8 bench (tools/p8_bench.py): imported from
        the corpus with its driver, pushed, run uncapped, measured as a
        roster cart once its scenario has reached play, removed. A cart the
        corpus lacks is ABSENT: its metrics None and information only, the
        condition `p8_absent` naming it, and nothing fails."""
        import p8_bench
        lid = entry["lid"]
        label = p8_bench.label(lid)
        if p8_bench.source(lid) is None:
            for suffix, unit, better in ((" fps", "fps", HIGHER),
                                         (" frame", "ms", LOWER)):
                self.metrics[label + suffix] = metric(None, unit, better,
                                                      gated=False)
            self.conditions.setdefault("p8_absent", []).append(lid)
            return
        work = tempfile.mkdtemp(prefix="moy_p8_bench_")
        try:
            local = p8_bench.build(entry, os.path.join(work, p8_bench.folder(lid)))
            self._p8_bench(entry, local)
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _p8_bench(self, entry, local):
        import p8_bench
        import push_cart
        b = self.b
        lid = entry["lid"]
        folder = p8_bench.folder(lid)
        t = time.monotonic()
        fresh = push_cart.push_folder(b, self.board_dir, local, folder)
        self.phases["%s push" % p8_bench.label(lid)] = round(time.monotonic() - t, 1)
        uncap_was = bool(b.pyval("getattr(ws, 'uncap', False)", timeout=10))

        def ready(board, running):
            self.conditions.setdefault("p8_play", {})[lid] = self._p8_play(entry)
        try:
            b.cmd("uncap 1", wait_for="REMOTE uncap")
            self.cart(p8_bench.title(lid), p8_bench.label(lid), ready=ready,
                      split=True, done=lambda: self._p8_look(entry, local))
        finally:
            b.cmd("uncap %d" % uncap_was, wait_for="REMOTE uncap")
            if fresh:
                push_cart.drop_folders(b, [folder])

    def _p8_look(self, entry, local):
        """The running cart's canvas beside what this checkout's engine draws
        of the same build (p8_bench.py, THE PICTURE), kept as the condition
        `p8_picture`. One that has other colours fails the cart's phase."""
        import board
        import p8_bench
        here = p8_bench.picture(local, entry["play"])
        if here is None:
            self.conditions.setdefault("p8_picture", {})[entry["lid"]] = None
            self.log("%s: no Lua engine here to draw its picture" % entry["lid"])
            return
        there, _w, _h = board.grab(self.b, "game")
        share = round(p8_bench.alike(here, there), 2)
        self.conditions.setdefault("p8_picture", {})[entry["lid"]] = share
        if share < p8_bench.ALIKE:
            raise RuntimeError("the wrong picture: %.0f%% of its pixels have the colours "
                               "this checkout's engine draws, under %.0f%%"
                               % (100 * share, 100 * p8_bench.ALIKE))

    def _p8_play(self, entry):
        """Waits for the scenario's `play` tick (`p8bench_tick`, the driver's
        count of logic ticks); the tick it read. A run that failed, or has
        not reached it in the time its ticks take at a quarter of the cart's
        rate (a scenario that stalled), fails the cart's phase."""
        import p8_bench
        b = self.b
        want = entry["play"]
        limit = time.monotonic() + max(20.0, 4.0 * want / p8_bench.RATE)
        tick = None
        while time.monotonic() < limit:
            tick, error = b.pyval(p8_bench.TICK_READ, timeout=10) or (None, None)
            if error:
                raise RuntimeError("the cart failed at tick %r: %s" % (tick, error))
            if isinstance(tick, int) and tick >= want:
                return tick
            b.drain(0.5)
        raise RuntimeError("the scenario stalled at tick %r of %d" % (tick, want))

    # -- the whole stage ---------------------------------------------------

    def put_back(self, roster):
        """The roster's official seed carts a removal took off this board's
        store put back before anything is measured (CartManager.put_back),
        and said: a dev board's removal record never costs a pass its carts."""
        back = self.b.pyval("ws.carts.put_back(%r)" % list(roster), timeout=60)
        if back:
            self.log("put back %s: a removal record had taken %s off this board"
                     % (", ".join(back), "it" if len(back) == 1 else "them"))
            self.conditions["put_back"] = list(back)

    def push_fixtures(self, roster):
        """The roster's test fixtures, which no image carries, pushed for the
        run (push_cart.push_fixtures) and said. Returns the folders this
        pushed, which `run` removes after."""
        import push_cart
        pushed = push_cart.push_fixtures(self.b, self.board_dir, roster)
        if pushed:
            self.log("pushed %s for the run: a test fixture no image carries"
                     % ", ".join(pushed))
        return pushed

    def begin(self):
        """The board at its desk with no cart, the diag off and its wallpaper
        still (`still_desk`: a moving one holds memory of its own under
        everything read here), what it was noted for `end`."""
        b = self.b
        st = b.state()
        if st.get("cart"):
            b.leave_cart()
            st = b.state()
        self.windowed = st.get("desk") is not None
        self.diag_was = bool(st.get("diag"))
        self.chip = bool(b.pyval("bool(ws.show_fps)", timeout=10, strict=True))
        self.conditions.update(wifi_held=st.get("wifi_held"),
                               windowed=self.windowed)
        if self.diag_was:
            self.diag(False)
        else:
            b.pyexec("ws.show_fps = False", strict=True)
        self._wall = self.still_desk()
        self._wall.__enter__()

    def end(self, pushed=()):
        """The board as `begin` found it: no cart, the carts it pushed gone,
        the wallpaper, the diag and the FPS chip as they were."""
        import push_cart
        b = self.b
        if b.state().get("cart"):
            b.leave_cart()
        push_cart.drop_folders(b, list(pushed))
        wall, self._wall = self._wall, None
        if wall is not None:
            wall.__exit__(None, None, None)
        if self.diag_was:
            b.cmd("diag 1", wait_for="REMOTE diag")
        b.pyexec("ws.show_fps = %r" % self.chip)

    def tiles(self):
        """The titles of the run tiles on the board's home."""
        # an image from before phase 9 has no ws.home: its console's own
        return set(self.b.pyval(
            "[c.get('title') for c in (getattr(getattr(ws, 'home', None), "
            "'runnable_items', None) or ws._runnable_items)()]",
            timeout=20, strict=True) or ())

    def run(self, roster, compiled=True):
        self.begin()
        pushed = []
        try:
            self._phase(BOOT_ANIM, self.boot_anim)
            self._phase("desk idle", self.desk_idle)
            self._phase("heap", self.heap)
            self._phase("sram", self.sram)
            self._phase("desk idle loop", self.desk_loop)
            if self.windowed:
                self._phase("window drag", self.drag)
            self.put_back(roster)
            pushed = self.push_fixtures(roster)
            tiles = self.tiles()
            for title in roster:
                if title not in tiles:
                    self.errors[title] = ("not a run tile on this board's "
                                          "home: not measured")
                    continue
                self._phase(title, lambda t=title: self.cart(t))
            if compiled:
                self._phase(COMPILED, self.compiled)
        finally:
            self.end(pushed)
        return self.metrics


# -- the command line ----------------------------------------------------------


def parser():
    ap = argparse.ArgumentParser(
        prog="tools/board.py perf-baseline",
        description="Measure one board's perf set, record it, print the "
                    "block beside the previous run.")
    import board
    ap.add_argument("board", choices=sorted(board.boards()),
                    help="the board id (the [board] ota id)")
    ap.add_argument("--port", help="its port (default: resolved)")
    ap.add_argument("--force", action="store_true",
                    help="open a port another process holds (your own stale one)")
    ap.add_argument("--out", help="also write the record to this file")
    ap.add_argument("--image", help="the commit the board's image was built "
                                    "from; required unless --flashed, since "
                                    "the image carries no commit")
    ap.add_argument("--flashed", action="store_true",
                    help="this pass flashed the image in dist/")
    ap.add_argument("--carts", help="comma-separated titles in place of the "
                                    "#66 roster")
    ap.add_argument("--no-compiled", action="store_true",
                    help="skip the compiled cart")
    ap.add_argument("--no-history", action="store_true",
                    help="write --out only, append nothing to the history")
    ap.add_argument("-v", "--verbose", action="store_true")
    return ap


def main(argv=None):
    a = parser().parse_args(argv)
    import board_session
    try:
        with board_session.take(a.board):
            return _main(a)
    except board_session.BoardSessionHeld as exc:
        print("perf: %s" % exc, file=sys.stderr)
        return 2


def _main(a):
    import board
    import board_pass
    import p4_perf
    dirs = board.boards()
    if a.board not in dirs or not board.is_console(dirs[a.board]):
        print("perf: %r is not a console board (%s)"
              % (a.board, ", ".join(sorted(n for n in dirs
                                           if board.is_console(dirs[n])))),
              file=sys.stderr)
        return 2
    d = dirs[a.board]
    if not a.flashed and not a.image:
        # The image carries no commit (tools/esp32_build_lib.sh stamps it beside
        # the build, not into it), so dist/ names what the board holds only
        # when this pass just flashed it.
        print("perf: say which image %s holds: --image COMMIT (dist/ is this "
              "tree's build, not necessarily the board's)" % a.board, file=sys.stderr)
        return 2
    image = board_pass.image_path(d)
    sha, size = image_facts(image) if a.flashed else (None, None)
    commit = a.image or board_pass.image_stamp(d)
    roster = ([t.strip() for t in a.carts.split(",") if t.strip()]
              if a.carts else list(p4_perf.DEFAULT_ROSTER))
    t0 = time.monotonic()
    try:
        b = board.attach(a.board, dirs, a.port, a.force,
                         log=(lambda s: print("  | " + s)) if a.verbose else None)
    except board.BoardError as exc:
        print(exc, file=sys.stderr)
        return 2
    try:
        if board.state_or_none(b) is None:
            print("perf: %s is not at its console" % a.board, file=sys.stderr)
            return 2
        stage = Stage(b, a.board, d, log=lambda s: print("perf: " + s, flush=True))
        turned = is_turned(b, d)
        stage.run(roster, compiled=not a.no_compiled)
    finally:
        b.close()
    rec = record(a.board, stage.metrics, commit,
                 image={"stamp": commit, "sha256": sha, "bytes": size,
                        "flashed": bool(a.flashed)},
                 secs=time.monotonic() - t0,
                 conditions=dict(stage.conditions, phases=stage.phases),
                 errors=stage.errors,
                 protocol=protocol(FRESH, roster if a.carts else None, turned))
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w") as f:
            json.dump(rec, f, indent=1)
    if not a.no_history:
        path = append(rec)
        print("perf: recorded in %s" % path)
    print(block(rec, previous(history(a.board), rec)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
