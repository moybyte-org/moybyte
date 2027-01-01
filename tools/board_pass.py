#!/usr/bin/env python3
# Map (grep -n a name to jump there):
#   PassError           a pass that cannot start, in words a person can act on
#   Row                 one board's result: its counts, times and note
#   plan                the boards a pass runs, or why it cannot start
#   run_board           one board, start to finish: build, flash, suite
#   suite_cmd           the one suite's pytest command
#   glass_env           the suite's environment: its board, its pair stage's peer
#   suite_perf          a suite and the perf record it writes
#   chaos_stage         the suite's chaos checks under each mode of the ledger's lever
#   retro_build         the emulator bench's modules, built once for the pass
#   link_lack           what a console lacks of the link a Zero plays over
#   pair_console        the console a Zero's pair stage plays against
#   pair_stage          each Zero against that console, after every board's suite
#   serve_mirror        this machine's browser console mirror, for the online boards' suites
#   table               the one table, a row a board
#   main                the pass
"""A board pass in one command: build each board's image from THIS tree, flash
it, wait for the fresh boot, run its on-glass suite, print one table.

    tools/board.py pass tdeck p4            build, flash, suite, on two boards
    tools/board.py pass --all -k wasm       every console board; -k goes to pytest
    tools/board.py pass tdeck --skip-build  flash the image already in dist/
    tools/board.py pass tdeck --no-flash    the suite only, on the image the board has
    tools/board.py pass --all --shot        ...and a screenshot of each at the end
    tools/board.py pass tdeck --no-perf     the suite writes no perf record
    tools/board.py pass --all --record      the landing pass: each record joins
                                            the board's perf history
    tools/board.py pass --all --build-only  every board's image, the Zero's too;
                                            no board attached (preflight's lane)

It is ONE job however many boards it covers: start it in the background and
take its one completion notice. It prints a line naming the log directory,
then nothing until the table and its wall time, which are always its last
lines.

THE SUITE IS ONE (tests/glass): each board runs it with its id and port
(MOYBYTE_GLASS_BOARD, MOYBYTE_GLASS_PORT), and its board.toml's
capabilities say which checks run there (tools/board_caps.py). Every board
runs from the first minute, the Zeros included.

THE RETRO BENCH'S modules (tools/retro_bench.py) are built once too, for the
chips in the pass, from the sources its cache holds; a pass fetches none,
and where there are none it says so in a line and the bench does not run.

THE PAIR STAGE follows when a Zero and a console are both in the pass:
once their own suites have ended, tests/glass/test_pair.py runs on the
Zero with the console as its peer (MOYBYTE_GLASS_PEER,
MOYBYTE_GLASS_PEER_PORT) -- the page's match against it, beams each way
and Moy Mesh over LoRa -- one Zero at a time, a row of its own
(`xiao_zero+tdeck`). The console is the first of PAIR_CONSOLES whose suite
ran (pair_console): the T-Deck where it is in the pass, as Moy Mesh needs
its LoRa, and a check whose peer lacks what it needs skips by capability.
Two Zeros in the pass pair with each other after that, for the beam between
their pages (`xiao_zero+c3_zero`), with or without a console.
A P4's radio is its C6, whose slave has ESP-NOW or not by the unit, so the
stage asks it (link_lack) and passes over one without; where no console of
the pass has it, the stage says so and runs nothing.

THE CHAOS STAGE follows each suite on a board whose set has `caches`
(tools/board_caps.py: every console): the suite's checks marked `chaos`
(tests/glass/__init__.py) run again, once with the PSRAM ledger's chaos
lever at `drop` (every unheld cache dropped at each take) and once at
`refuse` (every cache refused), thrown by the dev channel's `chaos` word
(native/moy_kernel/memory_budget.md §4.3) and off again after. A row each
(`p4:chaos-drop`), whose failures fail the pass like the suite's; `-k`
selects within it too. No perf record: chaos frames measure nothing.

A SUITE THAT CAN'T GO ON ENDS WITH ONE FAILURE (tests/glass_over.py), its
later checks counted as not run and its board's later stages left out; a row
with a check not run is not ok, nor one whose pytest ended other than by its
last check. A console a check found away from its desk, and that came back, is
a line under the table.

THE MIRROR IS THE PASS'S: with an online board in it (board.toml's `[web]
console`), this tree's
firmware/web_runner/serve.py serves the mirror on this machine that every
image names (tools/gen_web_blob.py, THE MIRRORS) from before the first suite
to after the pair stage. The boards' suites run at once and each loads its
pages' console from it, so a mirror one suite started and stopped at its end
would go from under the other's (the XIAO's Moy Mesh check, 2026-11-28: "the
pack ... unreachable", minutes after the C3's suite ended).

One row a board: the commit its image was built from (`+` when the tree had
tracked changes on top), the OTA-slot headroom the build printed, the suite's
passed/skipped/failed/not-run counts, where its time went (the build's wait for the
configure lock, build, flash, boot to the desk, suite, the board's total) and the
failing tests by name; a suite past its target (SUITE_TARGET_S) has a `!` and
a line under the table. Under the table, each board's perf block, then the
pass's wall time; every time is also appended to the machine's timing log
(tools/timings.py, tool `pass`), and each suite's junit XML, its per-test
times, is kept in `~/.cache/moybyte/junit/<board>/` (MOYBYTE_JUNIT_DIR
overrides). Every step's full output goes to a log file under one directory,
whose path is printed.

THE PERF RECORD is the suite's own (tests/glass/perf.py, unless `--no-perf`
says not to): its perf checks measure the start probe, the roster, the
starts under a grown Lua heap and the drift of the end from the start, gate
each number against the board's history, and write one record of the `pass`
protocol where the pass says (MOYBYTE_PERF_OUT, with MOYBYTE_PERF_IMAGE the
stamp of the image it flashed: `<board>.perf.json` in the log directory).
Only a pass run with `--record` (the main session's landing pass, owner
2026-12-05) appends it to the machine's history
(`~/.cache/moybyte-perf/<board>.jsonl`), which every gate reads; any other
pass gates against that history and adds nothing to it. Every pass prints
the block under the table: each metric beside the median of the board's
last runs, a move past its band or a metric that measured nothing marked,
and the internal SRAM parts that moved since the board's run before. A move
past its band, or a lost metric, fails the suite's check after a second
reading (tools/perf_pass.py, THE GATE), and the board's row names each
metric the gate failed (`perf WORSE: ...`) and fails the pass. The pass
then prints the command that writes the committed ledger
(`docs/perf/ledger.md`, tools/perf_ledger.py) from these records, and after a
build the one that writes the image ledger (`docs/perf/image.md`,
tools/image_ledger.py, from the record each build appends); it never writes
either itself. A figure that has read nothing, or one value, on every board
for ten records is named in a line (tools/perf_ledger.py, `still`).
The suites run at once, so a check that measures a cart takes
that cart's perf lock (tests/glass/perf.py): two consoles in the same
two-player cart at once form a match and measure its shared tick.

A PASS THAT BUILDS builds the browser console first
(`firmware/web_runner/build.sh`, once), because every image names the digest
of this tree's bundle and the add-on cart the pass installs is packed from it.

JET TEAPOT'S MODULES ARE BUILT BESIDE THE BOARDS (`carts_ahead`): every
console's suite measures the cart, and one that built it itself would hold
its board idle for the compile and the link.

A SHARED MAIN CHECKOUT IS REFUSED FOR A BUILD OR A FLASH (`--main` overrides): one that
worktrees hang off (`tools/worktree.py new NAME`) is the checkout every
session on the machine flashes from, and a build writes its `dist/` and each
board's `.build/`. Build in a worktree. A clone with no worktree is its one
person's, and builds where it is: preflight's image lane runs there as is.

EVERY BOARD BUILDS AT ONCE, their configure steps one at a time. Every ESP32
build checks out the same git component from the component manager's one
cache while it configures, so two builds configuring at the same moment race
on its index.lock (`.claude/rules/boards.md`). The build itself holds an
flock under ~/.cache/moybyte while it configures and lets go at its first
compiled step (tools/esp32_build_lib.sh `moybyte_configure_lock`), across
every pass and worktree on the machine; the wait is the row's `wait` column.
A build that lost the race anyway is run again (twice at most, after a
pause). Each board's whole run (build, flash, suite) goes in its own thread;
the ports are resolved once, up front, and passed to every step, because
four boards share one usb id.

THE BOARD IS LEFT AT ITS LAUNCHER (`board.py desk` after the suite), the
every console at volume 0: the dev channel's `vol 0` is sent before the flash, so
the boot chime of every reset in the pass is silent (the console keeps its
volume for the kernel's next boot), and again before and after the suite. Its
screen is at its lowest light for the suite, and at its own again after.
`--all` is the console boards. A headless board is passed by name: build,
flash, a reset through esptool to its boot line, and the suite, nothing a
console's dev channel answers (no desk, add-on or shot). Its perf numbers
are its suite's: the suite writes them as one record where the pass says
(MOYBYTE_PERF_OUT), and the pass appends it to the board's history and
prints its block as it does a console's. The pass holds each board's
session from the start to its table (tools/board_session.py); a board in
another session, or whose port another process holds, is skipped, naming
the holder.
"""

import argparse
import contextlib
import json
import os
import random
import re
import shlex
import socket
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import board_caps                                                  # noqa: E402
import board_flash                                                 # noqa: E402
import board_session                                               # noqa: E402
import board                                                       # noqa: E402
import board_config                                                # noqa: E402
import gen_web_blob                                                # noqa: E402
from board_flash import in_main_checkout                           # noqa: E402
import perf_ledger                                                 # noqa: E402
import perf_pass                                                   # noqa: E402
import retro_bench                                                 # noqa: E402
import suite_counts                                                # noqa: E402
import timings                                                     # noqa: E402

BOARD_PY = os.path.join(HERE, "board.py")
# Every image names the digest of this tree's browser console bundle, so a
# pass that builds images builds the bundle first.
WEB_BUILD = os.path.join(ROOT, "firmware", "web_runner", "build.sh")
WEB_RUNNER = os.path.join(ROOT, "firmware", "web_runner")
RETRO_BENCH = os.path.join(HERE, "retro_bench.py")
JET_CART = os.path.join(HERE, "jet_cart.py")
# What a build that lost the component cache's index.lock prints, CMake's
# wrap between the two halves included; such a build runs again after a pause
# drawn from RETRY_PAUSE_S.
LOST_RACE = "index.lock':\n  File exists"
LOST_RACE_RE = re.compile(r"index\.lock':\s+File exists")
RETRIES = 2
RETRY_PAUSE_S = (5.0, 20.0)
# The build's wait for the configure lock, as its phase table prints it.
LOCK_RE = re.compile(r"^== time: lock (?:(\d+)m)?([\d.]+)s$", re.M)
FLASH_RE = re.compile(r"board flash: written in ([\d.]+)s")
HEADROOM_RE = re.compile(r"App image: \d+ bytes of a \d+-byte \S+ slot -- "
                         r"(-?\d+) bytes headroom")
# The one suite every board runs, and the pair stage's module in it.
SUITE = "tests/glass"
PAIR = "tests/glass/test_pair.py"
# The consoles a Zero's pair stage plays against, in the order they are asked
# (pair_console): the T-Deck first (the one with LoRa). tests/test_board_pass.py holds every console with `play`
# (the netplay core) to this list.
PAIR_CONSOLES = ("tdeck", "cores3", "guition_s3", "p4", "elecrow_p4", "guition_p4")
# What a pass sets for the suite; a value the caller exported is not passed on.
GLASS_ENV = ("MOYBYTE_GLASS_BOARD", "MOYBYTE_GLASS_PORT", "MOYBYTE_GLASS_PEER",
             "MOYBYTE_GLASS_PEER_PORT", "MOYBYTE_GLASS_CHAOS")
# The chaos stage's modes, in its order (the dev channel's `chaos` word).
CHAOS_MODES = ("drop", "refuse")


class PassError(RuntimeError):
    """A pass that cannot start, in words a person can act on."""


# A row's time columns, in the order a board takes them.
STEPS = ("wait", "build", "flash", "boot", "suite", "total")


class Row:
    """One board's result. `note` names the step that stopped it, if one did."""

    def __init__(self, name):
        self.name = name
        self.image = "-"
        self.headroom = "-"
        self.passed = self.skipped = self.failed = self.not_run = None
        self.failing = []
        # Where the suite found the console away from its desk.
        self.brought = []
        # What it took off its store, and what it left for somebody to look at.
        self.store = []
        self.note = ""
        self.logs = []
        # The suite's perf record, or why there is none ("" when it did not run).
        self.perf = None
        self.perf_note = ""
        # The gate's verdicts on the record, and the metrics it failed.
        self.verdicts = None
        self.perf_fails = []
        # Seconds per step, None for a step the board did not take.
        self.times = dict.fromkeys(STEPS)
        # The seconds pytest's whole run of the suite took, None for a -k one.
        self.ran = None
        # The chaos stage's rows, a mode each, after this board's suite.
        self.chaos = []

    def suite_log(self):
        """The log of the step that stopped the row or ran its suite."""
        return self.logs[-1]

    def count(self, got):
        """A suite's `Counts` into the row."""
        for k in suite_counts.Counts._fields:
            setattr(self, k, getattr(got, k))

    @property
    def ok(self):
        return (not self.note and self.failed in (0, None) and not self.not_run
                and not self.perf_fails)

    def cells(self):
        def n(v):
            return "-" if v is None else str(v)
        def t(v):
            return "-" if v is None else timings.dur(v)
        why = self.note or ", ".join(
            self.failing + (["perf WORSE: " + ", ".join(self.perf_fails)]
                            if self.perf_fails else []))
        over = SUITE_TARGET_S.get(self.name) and self.ran is not None \
            and self.ran > SUITE_TARGET_S[self.name]
        return ([self.name, self.image, self.headroom, n(self.passed),
                 n(self.skipped), n(self.failed), n(self.not_run)]
                + [t(self.times[k]) + ("!" if k == "suite" and over else "") for k in STEPS]
                + [why])


# -- what a pass covers --------------------------------------------------------


def plan(a, dirs, main_checkout):
    """The boards this pass runs, in tree order; raises PassError on a
    refusal."""
    consoles = [n for n in sorted(dirs) if board.is_console(dirs[n])]
    if a.all and a.boards:
        raise PassError("name boards or pass --all, not both")
    if a.build_only and (a.skip_build or a.no_flash or a.shot or a.k):
        raise PassError("--build-only builds, and nothing else")
    if a.record and (a.no_perf or a.k or a.build_only):
        raise PassError("--record appends the whole suite's perf record: "
                        "not with --no-perf, -k or --build-only")
    if a.build_only:
        consoles = sorted(dirs)
    names = consoles if a.all else a.boards
    if not names:
        raise PassError("which boards? name them (%s) or pass --all"
                        % ", ".join(consoles))
    for n in names:
        if n not in dirs:
            raise PassError("no board %r -- one of %s" % (n, ", ".join(consoles)))
    if not a.no_flash and main_checkout and not a.main:
        raise PassError(
            "this is the main checkout, and worktrees hang off it: a build here "
            "overwrites dist/ and the boards' .build/ trees, and a flash takes "
            "whatever was built here last. "
            "Run it from a worktree (`tools/worktree.py new NAME`), or pass "
            "--main to do it here on purpose.")
    return list(dict.fromkeys(names))


# -- the steps ----------------------------------------------------------------


def run_logged(cmd, log, env=None):
    """Run `cmd` from the tree's root with its output appended to `log`."""
    with open(log, "a") as out:
        out.write("$ %s\n" % shlex.join(cmd))
        out.flush()
        return subprocess.call(cmd, stdout=out, stderr=subprocess.STDOUT,
                               cwd=ROOT, env=env)


def lock_wait(log):
    """Seconds the build in `log` waited for the configure lock, summed over
    its attempts; 0.0 when it printed none."""
    try:
        with open(log, errors="replace") as f:
            text = f.read()
    except OSError:
        return 0.0
    return sum(int(m or 0) * 60 + float(s) for m, s in LOCK_RE.findall(text))


def build(run, board_dir, log):
    """build.sh, run again when it lost the component cache's lock."""
    for attempt in range(RETRIES + 1):
        start = os.path.getsize(log) if os.path.exists(log) else 0
        rc = run(["bash", os.path.join(board_dir, "build.sh")], log)
        if rc == 0 or attempt == RETRIES:
            return rc
        with open(log, errors="replace") as f:
            f.seek(start)
            if not LOST_RACE_RE.search(f.read()):
                return rc
        with open(log, "a") as f:
            f.write("board pass: lost the component cache's lock; again\n")
        time.sleep(random.uniform(*RETRY_PAUSE_S))
    return rc


def image_path(board_dir):
    return os.path.join(ROOT, board.board_file(board_dir).get("flash", {})
                        .get("image", ""))


def image_built_since(board_dir, since):
    """Whether the image in dist/ was written at or after `since` (wall
    seconds, a second's slack for the filesystem's coarse clock): a build
    that answered 0 without linking leaves the last one, which is not this
    tree's."""
    try:
        return os.path.getmtime(image_path(board_dir)) >= since - 1.0
    except OSError:
        return False


def image_stamp(board_dir):
    """The commit the image in dist/ was built from (board_flash.image_commit)."""
    return board_flash.image_commit(image_path(board_dir))


def headroom_of(log):
    try:
        with open(log, errors="replace") as f:
            hits = HEADROOM_RE.findall(f.read())
    except OSError:
        return "-"
    return "%d KB" % (int(hits[-1]) // 1024) if hits else "-"


def junit_dir():
    return os.environ.get("MOYBYTE_JUNIT_DIR") or os.path.join(
        os.path.expanduser("~"), ".cache", "moybyte", "junit")


def keep_junit(name, xml, partial=False, when=None):
    """Copy a suite's junit XML into the machine's history,
    `<junit dir>/<board>/<date>_<checkout>_<rev>[_k].xml`, so per-test times
    outlive the pass's log directory (docs/testing_2026-12.md, P0). A run
    filtered by `-k` is marked `_k`. Returns the copy's path, or None."""
    if not os.path.isfile(xml):
        return None
    checkout, rev = timings.checkout_and_rev()
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(when))
    d = os.path.join(junit_dir(), name)
    os.makedirs(d, exist_ok=True)
    out = os.path.join(d, "%s_%s_%s%s.xml" % (stamp, checkout, rev,
                                            "_k" if partial else ""))
    with open(xml, "rb") as src, open(out, "wb") as dst:
        dst.write(src.read())
    return out


# Each board's suite target, the minutes of pytest's own run (its perf and
# drift checks in it; the build, flash and boot out): docs/testing_2026-12.md
# section 7. A suite past its target is flagged under the table, a report as
# tools/timings.py's slow flag is.
SUITE_TARGET_S = {b: 15 * 60 for b in ("tdeck", "guition_s3", "cores3", "guition_p4", "p4",
                                       "elecrow_p4", "xiao_zero", "c3_zero")}


def junit_seconds(path):
    """The seconds pytest's run took by its junit XML, None with none."""
    try:
        suites = list(ET.parse(path).getroot().iter("testsuite"))
    except (OSError, ET.ParseError):
        return None
    return sum(float(x.get("time") or 0) for x in suites) if suites else None


def past_target(rows):
    """The lines that name each whole suite (no -k) past its target."""
    out = []
    for r in rows:
        want = SUITE_TARGET_S.get(r.name)
        if want and r.ran is not None and r.ran > want:
            out.append("%s: its suite ran %s, past its target %s (docs/testing_2026-12.md "
                       "section 7)" % (r.name, timings.dur(r.ran), timings.dur(want)))
    return out


def count_suite(row, xml, rc, path, partial):
    """A suite's counts into `row`, from its junit XML and pytest's exit code
    `rc`: a run that ended any other way than by its last check (0, or 1 with
    failures; 5, none selected, for a `-k` one) is the row's note, for its XML
    holds only what ran before."""
    got = suite_counts.junit_counts(xml)
    if got is None:
        row.note = row.note or "suite did not run (%s)" % os.path.basename(path)
        return
    row.count(got)
    if rc not in (0, 1, None) and not (rc == 5 and partial):
        row.note = row.note or "suite ended early (%s): %s" % (
            os.path.basename(path), got.ended if rc == suite_counts.ENDED and got.ended
            else ", ".join(got.failing[-1:]) or "pytest's exit %s" % rc)


def run_board(name, a, ctx):
    """One board, start to finish. Never raises: a stopped step is the row's
    note, with the log that says why."""
    t0 = time.monotonic()
    row = Row(name)
    try:
        _run_board(row, a, ctx)
    except Exception as exc:  # noqa: BLE001 -- one board's crash is its row
        row.note = "pass error: %s" % (str(exc).splitlines() or [repr(exc)])[0]
    row.times["total"] = time.monotonic() - t0
    return row


def flash_split(log, start, secs):
    """(flash, boot) of a `board.py flash` that took `secs`, from the line it
    prints when the image is written; (secs, None) without one."""
    with open(log, errors="replace") as f:
        f.seek(start)
        m = FLASH_RE.search(f.read())
    if not m:
        return secs, None
    wrote = min(float(m.group(1)), secs)
    return wrote, secs - wrote


# The screen at its lowest light for the suite. The board keeps the level it
# had, so a pass that dies half way has it put back by the next one.
DIM = ("(lambda s, l: (s.get('pass_light') is None and "
       "s.set('pass_light', l.level('brightness')[0]), l.set_level('brightness', 0)) and 1)"
       "(ws.system, ws.settings_layer)")
UNDIM = ("(lambda s, l: s.get('pass_light') is not None and "
         "(l.set_level('brightness', s.get('pass_light')), s.set('pass_light', None)) and 1)"
         "(ws.system, ws.settings_layer)")
# The browsers a check paired taken off a console, by the names no person's
# browser has: a headless Chrome's (page_tail.js, browserName) and the bench
# client's. Their number. Run before a check pairs, after it, and after a pass's
# suite, so a check that failed or was killed leaves none behind.
BROWSERS_OFF = ("sum([ws.webhost.forget(k[0]) for k in ws.webhost.browsers() "
                "if k[3].split(' on ')[0] in ('Headless Chrome', 'zbench')])")


def _run_board(row, a, ctx):
    name = row.name
    d, port, run = ctx["dirs"][name], ctx["ports"][name], ctx["run"]
    logs = ctx["logdir"]

    def log(step):
        path = os.path.join(logs, "%s.%s.log" % (name, step))
        row.logs.append(path)
        return path

    def stop(why, path):
        with open(path, "a") as f:
            f.write("board pass: %s\n" % why)
        row.note = "%s (%s)" % (why, os.path.basename(path))
        return row

    def verb(*args):
        return [sys.executable, BOARD_PY, name] + list(args) + ["--port", port]

    if not a.no_flash and not a.skip_build:
        path = log("build")
        t, began = time.monotonic(), time.time()
        rc = build(run, d, path)
        row.times["wait"] = lock_wait(path)
        row.times["build"] = max(0.0, time.monotonic() - t - row.times["wait"])
        row.headroom = headroom_of(path)
        if rc != 0:
            return stop("build failed", path)
        if not image_built_since(d, began):
            return stop("no image built (the one in dist/ predates this build)", path)
        if a.build_only:
            row.image = image_stamp(d)
            return row
    if not a.no_flash:
        path = log("flash")
        if not os.path.isfile(image_path(d)):
            return stop("no image built", path)
        row.image = image_stamp(d)
        # The image this pass built is this pass's, wherever HEAD is by now.
        own = argparse.Namespace(**dict(vars(a), image_of=row.image.rstrip("+")
                                        if not a.skip_build else a.image_of))
        why = board_flash.refusal(d, own.image_of, a.main)
        if why:
            return stop(why, path)
        if board.is_console(d) and not board.holders(port):
            run(verb("tail", "1", "--send", "vol 0", "--grep", "REMOTE"), path)
        if board.holders(port):
            return stop("port held", path)
        start = os.path.getsize(path) if os.path.exists(path) else 0
        t = time.monotonic()
        rc = run(verb("flash", *board_flash.flash_args(own)), path)
        row.times["flash"], row.times["boot"] = flash_split(
            path, start, time.monotonic() - t)
        with open(path, errors="replace") as f:
            f.seek(start)
            for ln in f:
                if "sent `retry` once" in ln:
                    print("board pass: " + ln.strip(), flush=True)
        if rc != 0:
            return stop("flash failed", path)
    path = log("suite")
    t = time.monotonic()
    if board.holders(port):
        return stop("port held", path)
    console = board.is_console(d)
    if console:
        run(verb("desk"), path)
        run(verb("py", DIM), path)
    addon = console and not a.no_flash and board_config.web_console(d) != "online"
    if not addon:
        # What a script left on a board not flashed now goes, and the settings
        # page DIM loaded: the suite's start probe measures the heap at rest.
        # On a headless board the flash's installs reset it through its REPL;
        # a reset through esptool and its boot line put it where the suite
        # attaches.
        run(verb("reboot"), path)
    else:
        # The browser console add-on that fits the image just flashed, so the
        # suite's add-on check serves it (tests/on_glass.py), then a reboot:
        # the push's transfer keeps internal RAM for the boot, and the suite's
        # idle-desk SRAM checks read a fresh one.
        run(verb("addon"), path)
        run(verb("reboot"), path)
        run(verb("wait"), path)
    if console:
        run(verb("tail", "1", "--send", "vol 0", "--grep", "REMOTE"), path)
    xml = os.path.join(logs, "%s.junit.xml" % name)
    cmd = suite_cmd(SUITE, xml, a.k)
    env = glass_env(name, port)
    if os.path.exists(xml):
        os.remove(xml)
    rc = suite_perf(row, a, ctx, cmd, path, env)
    row.times["suite"] = time.monotonic() - t
    keep_junit(name, xml, partial=bool(a.k))
    if not a.k:
        row.ran = junit_seconds(xml)
    count_suite(row, xml, rc, path, bool(a.k))
    if console and not row.note and "caches" in board_caps.caps(d):
        chaos_stage(row, a, ctx)
    if console and not board.holders(port):
        run(verb("desk"), path)
        run(verb("py", UNDIM), path)
        run(verb("py", BROWSERS_OFF), path)
        run(verb("tail", "1", "--send", "vol 0", "--grep", "REMOTE"), path)
        if a.shot:
            run(verb("shot", os.path.join(logs, "%s.png" % name)), path)
    return row


def suite_cmd(suite, xml, k=None):
    cmd = [sys.executable, "-m", "pytest", suite, "-q", "-p", "no:cacheprovider",
           "--junitxml", xml]
    return cmd + (["-k", k] if k else [])


def glass_env(name, port, peer=None, peer_port=None):
    """The suite's environment: the board it runs on, and the pair stage's
    peer."""
    env = {k: v for k, v in os.environ.items() if k not in GLASS_ENV}
    env.update(MOYBYTE_GLASS_BOARD=name, MOYBYTE_GLASS_PORT=port)
    if peer:
        env.update(MOYBYTE_GLASS_PEER=peer, MOYBYTE_GLASS_PEER_PORT=peer_port)
    return env


def suite_perf(row, a, ctx, cmd, path, env):
    """A board's suite, which writes its perf record where it is told
    (MOYBYTE_PERF_OUT), read back into the row and, under `--record` alone,
    appended to the board's history. Pytest's exit code."""
    out = os.path.join(ctx["logdir"], "%s.perf.json" % row.name)
    if os.path.exists(out):
        os.remove(out)
    # A -k run's record would hold the checks it selected: no record.
    if not a.no_perf and not a.k:
        env["MOYBYTE_PERF_OUT"] = out
        if not a.no_flash and row.image not in ("-", "?"):
            env["MOYBYTE_PERF_IMAGE"] = row.image
    rc = ctx["run"](cmd, path, env=env)
    if a.no_perf or a.k:
        return rc
    try:
        with open(out) as f:
            row.perf = json.load(f)
    except (OSError, ValueError):
        row.perf_note = "%s: the suite wrote no perf record (%s)" % (
            row.name, os.path.basename(path))
        return rc
    if a.record:
        perf_pass.append(row.perf)
    return rc


def perf_gate(rows):
    """Each record's verdicts against its board's history, and the metrics
    the gate failed into the row: those its suite failed (the record's
    `worse`) and those the gate flags WORSE or LOST here."""
    for r in rows:
        if r.perf is None:
            continue
        r.verdicts = perf_pass.gate(r.perf, perf_pass.history(r.name))
        bad = list(r.perf.get("worse") or ())
        bad += [k for k, v in r.verdicts.items()
                if v["flag"] in perf_pass.FAILS and k not in bad]
        r.perf_fails = bad


def chaos_stage(row, a, ctx):
    """The suite's `chaos` checks on `row`'s board under each mode of the
    ledger's chaos lever (MOYBYTE_GLASS_CHAOS, which the suite throws on
    the board and puts off at its end), a row each in `row.chaos`."""
    name = row.name
    port, run = ctx["ports"][name], ctx["run"]
    for mode in CHAOS_MODES:
        r = Row("%s:chaos-%s" % (name, mode))
        row.chaos.append(r)
        path = os.path.join(ctx["logdir"], "%s.chaos-%s.log" % (name, mode))
        r.logs.append(path)
        if board.holders(port):
            r.note = "port held (%s)" % os.path.basename(path)
            continue
        xml = os.path.join(ctx["logdir"], "%s.chaos-%s.junit.xml" % (name, mode))
        if os.path.exists(xml):
            os.remove(xml)
        env = glass_env(name, port)
        env["MOYBYTE_GLASS_CHAOS"] = mode
        t = time.monotonic()
        rc = run(suite_cmd(SUITE, xml, a.k), path, env=env)
        run([sys.executable, BOARD_PY, name, "desk", "--port", port], path)
        r.times["suite"] = r.times["total"] = time.monotonic() - t
        keep_junit(r.name, xml, partial=bool(a.k))
        count_suite(r, xml, rc, path, bool(a.k))


# The version of the ESP-NOW shim in a C6's slave, None with none.
C6_SHIM = "__import__('moy_c6').shim_version()"


def link_lack(name, ctx):
    """Why console `name` cannot carry a Zero's link (ESP-NOW), or None where
    it can. A radio of the chip's own always can; a C6 can where its slave
    has the ESP-NOW shim, which the board at its desk is asked."""
    if "c6" not in board_caps.caps(ctx["dirs"][name]):
        return None
    path = os.path.join(ctx["logdir"], "%s.link.log" % name)
    ctx["run"]([sys.executable, BOARD_PY, name, "py", C6_SHIM, "--port",
                ctx["ports"][name]], path)
    with open(path) as f:
        said = [ln.split(" -> ", 1)[1].strip() for ln in f if ln.startswith(C6_SHIM + " -> ")]
    if said and said[-1].isdigit():
        return None
    return "its C6 has no ESP-NOW" if said and said[-1] == "None" else "its C6 did not answer"


def pair_console(rows, ctx):
    """(console, lacks): the console the pair stage takes, the first of
    PAIR_CONSOLES whose suite ran in this pass and whose radio carries the
    link, None where none does; and {console: why} of those passed over."""
    lacks = {}
    for n in PAIR_CONSOLES:
        row = rows.get(n)
        if row is not None and row.passed is not None and not row.note:
            why = link_lack(n, ctx)
            if why is None:
                return n, lacks
            lacks[n] = why
    return None, lacks


def retro_build(a, todo, dirs, run, logdir):
    """The Retro bench's modules (tools/retro_bench.py) for the chips of the
    pass's consoles with a native tier, once, before the boards' own runs.
    Nothing is fetched here: without the sources a line says the bench does
    not run. A Row where the build failed, else None."""
    chips = sorted({board.board_file(dirs[n])["board"]["chip"] for n in todo
                    if {"console", "elf"} <= board_caps.caps(dirs[n])})
    if not chips or a.build_only or (a.k and not re.search("retro|perf", a.k)):
        return None
    if retro_bench.trees() is None:
        print("retro bench: not measured, no emulator sources here "
              "(python3 tools/retro_bench.py --fetch)", flush=True)
        return None
    row = Row("retro")
    row.logs.append(os.path.join(logdir, "retro.build.log"))
    cmd = [sys.executable, RETRO_BENCH, "--build"]
    t = time.monotonic()
    if run(cmd + [w for c in chips for w in ("--chip", c)], row.logs[0]) == 0:
        return None
    row.note = "retro build failed (retro.build.log)"
    row.times["build"] = row.times["total"] = time.monotonic() - t
    return row


def carts_ahead(a, todo, dirs, run, logdir):
    """Jet Teapot's modules built into their cache (tools/jet_cart.py) while
    the boards build and flash, for the chips of the pass's consoles that
    measure it: a suite then copies them where it would compile them, its
    board waiting. Its thread, or None where no suite measures it. A build
    that fails here fails no board: the suite's own then says why."""
    chips = sorted({board.board_file(dirs[n])["board"]["chip"] for n in todo
                    if {"console", "wasm"} <= board_caps.caps(dirs[n])})
    if not chips or a.build_only or a.k:
        return None
    out = os.path.join(logdir, "carts_ahead")
    cmd = [sys.executable, JET_CART, out, "--cart", "teapot", "--unsigned"]
    for c in chips:
        cmd += ["--chip", c] + (["--native", c] if c in perf_pass.NATIVE_CHIPS else [])
    ahead = threading.Thread(
        target=run, args=(cmd, os.path.join(logdir, "carts.build.log")), daemon=True)
    ahead.start()
    return ahead


def pair_stage(a, ctx, rows, names):
    """tests/glass/test_pair.py on each Zero in the pass with pair_console's
    console as its peer, then on the first Zero with the second as its peer,
    once the boards' own suites ran: one pair at a time, a row each. Never
    raises."""
    zeros = [n for n in names if n in rows and rows[n].passed is not None
             and not board.is_console(ctx["dirs"][n])]
    if a.build_only or not zeros:
        return []
    peer, lacks = pair_console(rows, ctx)
    if peer is None:
        if lacks:
            print("pair stage: not run for %s, no console of this pass carries the link: %s"
                  % (", ".join(zeros), "; ".join("%s, %s" % kv for kv in lacks.items())))
    pairs = [(n, peer) for n in zeros if peer] + ([tuple(zeros[:2])] if len(zeros) > 1 else [])
    out = []
    for n, peer in pairs:
        row = Row("%s+%s" % (n, peer))
        out.append(row)
        console = peer not in zeros
        stem = os.path.join(ctx["logdir"], "%s.pair" % (n if console else row.name))
        path = stem + ".log"
        row.logs.append(path)
        ports = ctx["ports"]
        if board.holders(ports[n]) or board.holders(ports[peer]):
            row.note = "port held (%s)" % os.path.basename(path)
            continue
        xml = stem + ".junit.xml"
        if os.path.exists(xml):
            os.remove(xml)
        t, rc = time.monotonic(), None
        try:
            rc = ctx["run"](suite_cmd(PAIR, xml, a.k), path,
                            env=glass_env(n, ports[n], peer, ports[peer]))
            if console:
                ctx["run"]([sys.executable, BOARD_PY, peer, "desk", "--port",
                            ports[peer]], path)
        except Exception as exc:  # noqa: BLE001 -- one pair's crash is its row
            row.note = "pass error: %s" % (str(exc).splitlines() or [repr(exc)])[0]
        row.times["suite"] = row.times["total"] = time.monotonic() - t
        keep_junit(row.name, xml, partial=bool(a.k))
        count_suite(row, xml, rc, path, bool(a.k))
    return out


def mirror_port():
    """The port of the mirror on this machine the tree's images name, or None
    where they name none (gen_web_blob.default_mirrors)."""
    here = "http://%s:" % gen_web_blob.lan_address()
    for m in gen_web_blob.default_mirrors():
        if m.startswith(here):
            return int(m[len(here):].split("/", 1)[0])
    return None


def _answers(port):
    try:
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
        return True
    except OSError:
        return False


@contextlib.contextmanager
def serve_mirror(log):
    """This tree's serve.py on the mirror's port (mirror_port) for as long as
    the context lasts, its output in `log`. Nothing is started where the
    images name no mirror here or a server already answers on its port (the
    suites' `mirror` fixture says whether that one serves this tree's
    pack)."""
    port = mirror_port()
    if port is None or _answers(port):
        yield None
        return
    with open(log, "a") as out:
        proc = subprocess.Popen([sys.executable, "serve.py", str(port), "dist"],
                                cwd=WEB_RUNNER, stdout=out, stderr=subprocess.STDOUT)
    try:
        end = time.monotonic() + 10
        while not _answers(port) and proc.poll() is None and time.monotonic() < end:
            time.sleep(0.1)
        yield proc
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)


def perf_blocks(rows):
    """Each board's perf block: its metrics beside their baselines under the
    gate, the SRAM parts that moved since its last run at another commit."""
    out = []
    for r in rows:
        if r.perf is not None:
            rec = r.perf
            records = perf_pass.history(r.name)
            out.append(perf_pass.block(
                rec, perf_pass.previous(records, rec),
                r.verdicts if r.verdicts is not None else perf_pass.gate(rec, records)))
        elif r.perf_note:
            out.append(r.perf_note)
    return "\n".join(out)


def suite_notes(rows):
    """The lines that say where a suite found its console away from its desk
    and brought it back, which folders it took off the store or left
    there, and what of its record one reading does not settle
    (perf_pass.notes): no failure, and never silent."""
    return [line for r in rows for line in
            ["%s: brought back to its desk, %s" % (r.name, text) for text in r.brought]
            + ["%s: the store %s" % (r.name, text) for text in r.store]
            + ["%s: %s" % (r.name, text) for text in
               (perf_pass.notes(r.perf, r.verdicts) if r.perf and r.verdicts else ())]]


# -- the table ----------------------------------------------------------------


HEAD = (["board", "image", "headroom", "passed", "skipped", "failed", "not-run"]
        + list(STEPS) + ["failing / stopped at"])


def table(rows):
    lines = [HEAD] + [r.cells() for r in rows]
    widths = [max(len(ln[i]) for ln in lines) for i in range(len(HEAD) - 1)]
    out = []
    for ln in lines:
        out.append("  ".join(c.ljust(w) for c, w in zip(ln, widths))
                   + "  " + ln[-1])
    return "\n".join(s.rstrip() for s in out)


# -- the command line ---------------------------------------------------------


def parser():
    ap = argparse.ArgumentParser(
        prog="tools/board.py pass",
        description="Build, flash and suite each board; print one table.")
    ap.add_argument("boards", nargs="*", help="board ids (the [board] ota id)")
    ap.add_argument("--all", action="store_true", help="every console board")
    ap.add_argument("--skip-build", action="store_true",
                    help="flash the image already built")
    ap.add_argument("--no-flash", action="store_true",
                    help="the suite only, on the image each board has")
    ap.add_argument("--shot", action="store_true",
                    help="a screenshot of each board at the end")
    ap.add_argument("-k", help="passed to pytest: only the tests it selects")
    ap.add_argument("--no-perf", action="store_true",
                    help="the suite writes no perf record")
    ap.add_argument("--record", action="store_true",
                    help="append each suite's perf record to its board's "
                         "history (the landing pass); without it the pass "
                         "gates against the history and adds nothing")
    ap.add_argument("--build-only", action="store_true",
                    help="build each image and stop: no port, no flash, no "
                         "suite; with --all, every board the tree builds")
    ap.add_argument("--main", action="store_true",
                    help="build and flash in a main checkout with worktrees anyway")
    board_flash.flash_flags(ap, main=False)
    ap.add_argument("--logs", help="the log directory (default: one under "
                                   "$TMPDIR/board-pass)")
    return ap


def default_logdir():
    base = os.path.join(os.environ.get("TMPDIR", "/tmp"), "board-pass")
    return os.path.join(base, "%s-%s" % (os.path.basename(ROOT),
                                         time.strftime("%Y%m%d-%H%M%S")))


def resolve_ports(names, dirs, sessions):
    """{board: port} and the rows of boards that cannot be reached. Each
    board reached is held in `sessions` (an ExitStack) for the whole pass."""
    ports, stopped = {}, []
    for n in names:
        try:
            sessions.enter_context(board_session.take(
                n, "tools/board.py pass %s" % " ".join(names)))
        except board_session.BoardSessionHeld as exc:
            row = Row(n)
            row.note = "in a session: %s" % board_session.describe(exc.holder)
            stopped.append(row)
            continue
        try:
            p = board.stable(board.resolve(n, dirs)[0])
        except board.BoardError as exc:
            row = Row(n)
            row.note = str(exc).split(" -- ")[0]
            stopped.append(row)
            continue
        held = board.holders(p)
        if held:
            row = Row(n)
            row.note = "port held by pid %d: %s" % (held[0][0], held[0][1][:60])
            stopped.append(row)
            continue
        ports[n] = p
    return ports, stopped


def record(rows, wall, web, ok):
    """The pass's times into the machine's timing log. Never fails a pass."""
    try:
        whole = [("pass", wall)] + ([("pass/web", web)] if web is not None
                                    else [])
        timings.record("pass", whole, "ok" if ok else "fail")
        for r in rows:
            lanes = [(r.name, r.times["total"])] if r.times["total"] else []
            lanes += [("%s/%s" % (r.name, k), r.times[k])
                      for k in STEPS[:-1] if r.times[k] is not None]
            timings.record("pass", lanes, "ok" if r.ok else "fail")
    except OSError as exc:
        print("board pass: times not recorded (%s)" % exc)


def main(argv=None, run=run_logged, dirs=None, main_checkout=None):
    t0 = time.monotonic()
    a = parser().parse_args(argv)
    dirs = board.boards() if dirs is None else dirs
    if main_checkout is None:
        main_checkout = in_main_checkout()
    try:
        names = plan(a, dirs, main_checkout)
    except PassError as exc:
        print(exc, file=sys.stderr)
        return 2
    with contextlib.ExitStack() as sessions:
        return _run(a, names, dirs, run, sessions, t0)


def _run(a, names, dirs, run, sessions, t0):
    if a.build_only:
        ports, stopped = {n: None for n in names}, []
    else:
        ports, stopped = resolve_ports(names, dirs, sessions)
    logdir = a.logs or default_logdir()
    os.makedirs(logdir, exist_ok=True)
    print("board pass: %s  (logs: %s)" % (", ".join(names), logdir), flush=True)
    ctx = {"dirs": dirs, "ports": ports, "run": run, "logdir": logdir}
    todo = [n for n in names if n in ports]
    rows = {r.name: r for r in stopped}
    web = None
    if todo and not (a.skip_build or a.no_flash):
        web_log = os.path.join(logdir, "web.build.log")
        t = time.monotonic()
        rc = run(["bash", WEB_BUILD], web_log)
        web = time.monotonic() - t
        if rc != 0:
            for n in todo:
                rows[n] = Row(n)
                rows[n].note = "web build failed (web.build.log)"
                rows[n].logs.append(web_log)
            todo = []
    retro = (retro_build(a, todo, dirs, run, logdir)
             if todo and not (a.skip_build or a.no_flash) else None)
    online = [n for n in todo if board_config.web_console(dirs[n]) == "online"]
    ahead = carts_ahead(a, todo, dirs, run, logdir)
    with (serve_mirror(os.path.join(logdir, "mirror.log")) if online and not a.build_only
          else contextlib.nullcontext()):
        if todo:
            with ThreadPoolExecutor(max_workers=len(todo)) as pool:
                for row in pool.map(lambda n: run_board(n, a, ctx), todo):
                    rows[row.name] = row
        if ahead is not None:
            ahead.join()
        ordered = ([r for n in names for r in [rows[n]] + rows[n].chaos]
                   + pair_stage(a, ctx, rows, names) + ([retro] if retro else []))
    perf_gate(ordered)
    ok = all(r.ok for r in ordered)
    wall = time.monotonic() - t0
    record(ordered, wall, web, ok)
    print(table(ordered))
    for line in past_target(ordered) + suite_notes(ordered):
        print(line)
    for r in ordered:
        if (r.note or r.failed) and r.logs:
            print("%s: %s" % (r.name, r.suite_log()))
    blocks = perf_blocks(ordered)
    if blocks:
        print(blocks)
    if any(r.perf is not None for r in ordered):
        print("perf ledger: `%s` writes docs/perf/ledger.md from these "
              "records; commit it when you choose"
              % perf_ledger.regen_command())
        still = perf_ledger.still_text(perf_ledger.still(perf_pass.history_dir()))
        if still:
            print(still)
    if any(r.headroom != "-" for r in ordered):
        print("image ledger: `python3 tools/image_ledger.py` writes "
              "docs/perf/image.md from these builds' records; commit it when "
              "you choose")
    print("board pass: wall %s%s" % (
        timings.dur(wall),
        "" if web is None else ", browser console build %s" % timings.dur(web)))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
