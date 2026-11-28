#!/usr/bin/env python3
"""A board pass in one command: build each board's image from THIS tree, flash
it, wait for the fresh boot, run its on-glass suite, print one table.

    tools/board.py pass tdeck p4            build, flash, suite, on two boards
    tools/board.py pass --all -k wasm       every console board; -k goes to pytest
    tools/board.py pass tdeck --skip-build  flash the image already in dist/
    tools/board.py pass tdeck --no-flash    the suite only, on the image the board has
    tools/board.py pass --all --shot        ...and a screenshot of each at the end
    tools/board.py pass tdeck --no-perf     no perf stage after the suite
    tools/board.py pass --all --build-only  every board's image, the Zero's too;
                                            no board attached (preflight's lane)

It is ONE job however many boards it covers: start it in the background and
take its one completion notice. It prints a line naming the log directory,
then nothing until the table and its wall time, which are always its last
lines.

One row a board: the commit its image was built from (`+` when the tree had
tracked changes on top), the OTA-slot headroom the build printed, the suite's
passed/skipped/failed counts, where its time went (the build's wait for the
configure lock, build, flash, boot to the desk, suite, the board's total) and the
failing tests by name. Under the table, each board's perf block, then the
pass's wall time; every time is also appended to the machine's timing log
(tools/timings.py, tool `pass`), and each suite's junit XML, its per-test
times, is kept in `~/.cache/moybyte/junit/<board>/` (MOYBYTE_JUNIT_DIR
overrides). Every step's full output goes to a log file under one directory,
whose path is printed.

THE PERF STAGE runs after each board's suite unless `--no-perf` says not to
(tools/perf_pass.py: the desk idle, the heap, a window drag on a windowed
tier, the #66 roster's fps and frame ms, a compiled cart). Its record goes to
`<board>.perf.json` in the log directory and to the machine's history
(`~/.cache/moybyte-perf/<board>.jsonl`) under the `after-suite` protocol, and
its block sets each metric beside the board's last after-suite run at another
commit, a move past its noise band marked (never beside a `perf-baseline`
run, which measures a freshly booted board).
It is a report: the pass's exit code stays its suites'. The pass then prints
the command that writes the committed ledger (`docs/perf/ledger.md`,
tools/perf_ledger.py) from these records, and after a build the one that writes
the image ledger (`docs/perf/image.md`, tools/image_ledger.py, from the record
each build appends); it never writes either itself. The boards take the
stage one at a time, because two consoles in the same two-player cart form a
match and measure its shared tick.

A PASS THAT BUILDS builds the browser console first
(`firmware/web_runner/build.sh`, once), because every image names the digest
of this tree's bundle and the add-on cart the pass installs is packed from it.

THE MAIN CHECKOUT IS REFUSED FOR A BUILD (`--main` overrides): a build writes
`dist/` and each board's `.build/`, and those are the images every other
session flashes from. Build in a worktree (`tools/worktree.py new NAME`).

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
every board in QUIET at volume 0 (the dev channel's `vol 0`, before and after the suite).
`--all` is the console boards. A headless board is passed only by name and
only where it has a suite (both Zeros', tests/test_zero_on_glass.py): build,
flash, a reset through esptool to its boot line, and its suite, nothing a
console's dev channel answers (no desk, add-on or shot). Its perf numbers
are its suite's: the suite writes them as one record where the pass says
(MOYBYTE_ZERO_PERF_OUT), and the pass appends it to the board's history and
prints its block as the consoles' stage's. With the T-Deck in the same pass,
each Zero's suite runs after the T-Deck's row, one Zero at a time, given the
T-Deck's port (MOYBYTE_TDECK_PORT) for the match its page plays. A port
another process holds skips its board, naming the holder.
"""

import argparse
import json
import os
import random
import re
import shlex
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import board                                                       # noqa: E402
import perf_ledger                                                 # noqa: E402
import perf_pass                                                   # noqa: E402
import timings                                                     # noqa: E402

BOARD_PY = os.path.join(HERE, "board.py")
PERF_PY = os.path.join(HERE, "perf_pass.py")
# Every image names the digest of this tree's browser console bundle, so a
# pass that builds images builds the bundle first.
WEB_BUILD = os.path.join(ROOT, "firmware", "web_runner", "build.sh")
# Boards whose speaker stays silent on this desk.
QUIET = ("tdeck", "p4", "elecrow_p4", "cores3")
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
GATE_RE = re.compile(r"""on_glass\.gate\(\s*["'](MOYBYTE_\w+_PORT)["']""")
DIR_RE = re.compile(r"""ROOT\s*/\s*["']firmware["']\s*/\s*["'](\w+)["']""")
# A suite of several boards names each as a row: its port variable, then its
# board dir (tests/test_zero_on_glass.py's BOARDS).
ROW_RE = re.compile(r"""\(\s*["'](MOYBYTE_\w+_PORT)["']\s*,\s*"""
                    r"""ROOT\s*/\s*["']firmware["']\s*/\s*["'](\w+)["']\s*\)""")
# The console whose port a Zero's suite takes for its match, when it is in the
# same pass (after that console's own row), and the variable it reads.
MATCH_CONSOLE = "tdeck"
MATCH_VAR = "MOYBYTE_TDECK_PORT"


class PassError(RuntimeError):
    """A pass that cannot start, in words a person can act on."""


# A row's time columns, in the order a board takes them.
STEPS = ("wait", "build", "flash", "boot", "suite", "perf", "total")


class Row:
    """One board's result. `note` names the step that stopped it, if one did."""

    def __init__(self, name):
        self.name = name
        self.image = "-"
        self.headroom = "-"
        self.passed = self.skipped = self.failed = None
        self.failing = []
        self.note = ""
        self.logs = []
        # The perf stage's record, or why there is none ("" when it did not run).
        self.perf = None
        self.perf_note = ""
        # Seconds per step, None for a step the board did not take.
        self.times = dict.fromkeys(STEPS)

    def suite_log(self):
        """The log of the step that stopped the row or ran its suite: the
        last one but the perf stage's."""
        steps = [p for p in self.logs if not p.endswith(".perf.log")]
        return (steps or self.logs)[-1]

    @property
    def ok(self):
        return not self.note and self.failed in (0, None)

    def cells(self):
        def n(v):
            return "-" if v is None else str(v)
        def t(v):
            return "-" if v is None else timings.dur(v)
        why = self.note or ", ".join(self.failing)
        return ([self.name, self.image, self.headroom, n(self.passed),
                 n(self.skipped), n(self.failed)]
                + [t(self.times[k]) for k in STEPS] + [why])


# -- what a pass covers --------------------------------------------------------


def in_main_checkout(root=ROOT):
    """True when `root` is the repository's main checkout, not a worktree."""
    try:
        out = subprocess.run(
            ["git", "-C", root, "rev-parse", "--path-format=absolute",
             "--git-dir", "--git-common-dir"],
            capture_output=True, text=True, check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError):
        return False
    return len(out) == 2 and os.path.realpath(out[0]) == os.path.realpath(out[1])


def suites(root=ROOT, dirs=None):
    """{board: (suite path relative to root, the port variable it is gated
    on)}, read from each `tests/test_*_on_glass.py`: the variable its
    `on_glass.gate(...)` names and the board dir its session opens, or, in
    a suite of several boards, each (variable, board dir) row it names."""
    dirs = board.boards(root) if dirs is None else dirs
    by_dir = {os.path.basename(d): name for name, d in dirs.items()}
    out = {}
    tests = os.path.join(root, "tests")
    for f in sorted(os.listdir(tests)):
        if not (f.startswith("test_") and f.endswith("_on_glass.py")):
            continue
        with open(os.path.join(tests, f)) as fh:
            src = fh.read()
        rows = ROW_RE.findall(src)
        for var, bdir in rows:
            if bdir in by_dir:
                out[by_dir[bdir]] = ("tests/" + f, var)
        gate, bdir = GATE_RE.search(src), DIR_RE.search(src)
        if not rows and gate and bdir and bdir.group(1) in by_dir:
            out[by_dir[bdir.group(1)]] = ("tests/" + f, gate.group(1))
    return out


def plan(a, dirs, main_checkout):
    """The boards this pass runs, in tree order; raises PassError on a
    refusal."""
    consoles = [n for n in sorted(dirs) if board.is_console(dirs[n])]
    if a.all and a.boards:
        raise PassError("name boards or pass --all, not both")
    if a.build_only and (a.skip_build or a.no_flash or a.shot or a.k):
        raise PassError("--build-only builds, and nothing else")
    if a.build_only:
        consoles = sorted(dirs)
    names = consoles if a.all else a.boards
    if not names:
        raise PassError("which boards? name them (%s) or pass --all"
                        % ", ".join(consoles))
    for n in names:
        if n not in dirs:
            raise PassError("no board %r -- one of %s" % (n, ", ".join(consoles)))
        if n not in consoles and not (n in suites(dirs=dirs) and not a.all):
            raise PassError("%s has no on-glass suite and is never passed" % n)
    builds = not (a.skip_build or a.no_flash)
    if builds and main_checkout and not a.main:
        raise PassError(
            "this is the main checkout: a build here overwrites dist/ and the "
            "boards' .build/ trees, the images every other session flashes. "
            "Run it from a worktree (`tools/worktree.py new NAME`), or pass "
            "--main to build here on purpose.")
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
    """The commit the image in dist/ was built from, from the build's
    `ota_build.json` beside it; `?` from a build that did not stamp one."""
    path = os.path.join(os.path.dirname(image_path(board_dir)), "ota_build.json")
    try:
        with open(path) as f:
            return json.load(f).get("commit") or "?"
    except (OSError, ValueError):
        return "?"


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


def junit_counts(path):
    """(passed, skipped, failed, [failing test names]) from pytest's junit
    XML, or None when there is none (the run never got that far)."""
    try:
        tree = ET.parse(path)
    except (OSError, ET.ParseError):
        return None
    passed = skipped = 0
    failing = []
    for tc in tree.iter("testcase"):
        tags = {c.tag for c in tc}
        if tags & {"failure", "error"}:
            failing.append(tc.get("name") or "?")
        elif "skipped" in tags:
            skipped += 1
        else:
            passed += 1
    return passed, skipped, len(failing), failing


def run_board(name, a, ctx):
    """One board, start to finish. Never raises: a stopped step is the row's
    note, with the log that says why."""
    t0 = time.monotonic()
    row = Row(name)
    try:
        _run_board(row, a, ctx)
    except Exception as exc:  # noqa: BLE001 -- one board's crash is its row
        row.note = "pass error: %s" % (str(exc).splitlines() or [repr(exc)])[0]
    finally:
        if name == MATCH_CONSOLE and ctx.get("match_done") is not None:
            ctx["match_done"].set()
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
        if board.holders(port):
            return stop("port held", path)
        start = os.path.getsize(path) if os.path.exists(path) else 0
        t = time.monotonic()
        rc = run(verb("flash"), path)
        row.times["flash"], row.times["boot"] = flash_split(
            path, start, time.monotonic() - t)
        if rc != 0:
            return stop("flash failed", path)
    path = log("suite")
    t = time.monotonic()
    if board.holders(port):
        return stop("port held", path)
    console = board.is_console(d)
    if console:
        run(verb("desk"), path)
    if not console and not a.no_flash:
        # The flash's installs reset the board through its REPL; a reset
        # through esptool and its boot line put it where the suite attaches.
        run(verb("reboot"), path)
    if console and not a.no_flash:
        # The browser console add-on that fits the image just flashed, so the
        # suite's add-on check serves it (tests/on_glass.py), then a reboot:
        # the push's transfer keeps internal RAM for the boot, and the suite's
        # idle-desk SRAM checks read a fresh one.
        run(verb("addon"), path)
        run(verb("reboot"), path)
        run(verb("wait"), path)
    if name in QUIET:
        run(verb("tail", "1", "--send", "vol 0", "--grep", "REMOTE"), path)
    suite, var = ctx["suites"][name]
    xml = os.path.join(logs, "%s.junit.xml" % name)
    cmd = [sys.executable, "-m", "pytest", suite, "-q", "-p", "no:cacheprovider",
           "--junitxml", xml]
    if a.k:
        cmd += ["-k", a.k]
    env = dict(os.environ, **{var: port})
    if os.path.exists(xml):
        os.remove(xml)
    if console:
        run(cmd, path, env=env)
    else:
        zero_suite(row, a, ctx, cmd, path, env)
    row.times["suite"] = time.monotonic() - t
    keep_junit(name, xml, partial=bool(a.k))
    got = junit_counts(xml)
    if got is None:
        stop("suite did not run", path)
    else:
        row.passed, row.skipped, row.failed, row.failing = got
        if console and not a.no_perf and not board.holders(port):
            perf_stage(row, a, ctx, log("perf"))
    if console and not board.holders(port):
        run(verb("desk"), path)
        if name in QUIET:
            run(verb("tail", "1", "--send", "vol 0", "--grep", "REMOTE"), path)
        if a.shot:
            run(verb("shot", os.path.join(logs, "%s.png" % name)), path)
    return row


def zero_suite(row, a, ctx, cmd, path, env):
    """A Zero's suite, whose numbers are its perf record: written where the
    suite is told (MOYBYTE_ZERO_PERF_OUT), appended to the board's history
    and read back into the row. With the match's console in this pass, the
    suite runs after that console's row and holds it (one Zero at a time),
    its port given as the variable the suite's match reads."""
    out = os.path.join(ctx["logdir"], "%s.perf.json" % row.name)
    if os.path.exists(out):
        os.remove(out)
    if not a.no_perf:
        env["MOYBYTE_ZERO_PERF_OUT"] = out
        if not a.no_flash and row.image not in ("-", "?"):
            env["MOYBYTE_ZERO_IMAGE"] = row.image
    match = ctx.get("match_done")
    if match is None:
        ctx["run"](cmd, path, env=env)
    else:
        match.wait()
        with ctx["match_lock"]:
            env[MATCH_VAR] = ctx["ports"][MATCH_CONSOLE]
            ctx["run"](cmd, path, env=env)
    if a.no_perf:
        return
    try:
        with open(out) as f:
            row.perf = json.load(f)
    except (OSError, ValueError):
        row.perf_note = "%s: the suite wrote no perf record (%s)" % (
            row.name, os.path.basename(path))
        return
    perf_pass.append(row.perf)


def perf_stage(row, a, ctx, path):
    """tools/perf_pass.py on the board the suite just ran on, its record
    read back into the row. Never stops the row: no record is a note."""
    name = row.name
    out = os.path.join(ctx["logdir"], "%s.perf.json" % name)
    if os.path.exists(out):
        os.remove(out)
    cmd = [sys.executable, PERF_PY, name, "--port", ctx["ports"][name],
           "--out", out, "--protocol", perf_pass.AFTER_SUITE]
    if not a.no_flash and row.image not in ("-", "?"):
        # dist/ names the board's image only when this pass flashed it; under
        # --no-flash the stage refuses to guess, and the row has no record
        cmd += ["--image", row.image, "--flashed"]
    # One board's stage at a time: two boards in the same two-player cart
    # at once form a match and measure its shared tick, not the cart.
    with ctx["perf_lock"]:
        t = time.monotonic()
        ctx["run"](cmd, path)
        row.times["perf"] = time.monotonic() - t
    try:
        with open(out) as f:
            row.perf = json.load(f)
    except (OSError, ValueError):
        row.perf_note = "%s: the perf stage wrote no record (%s)" % (
            name, os.path.basename(path))


def perf_blocks(rows):
    """Each board's perf block, beside its last run at another commit under
    the same protocol."""
    out = []
    for r in rows:
        if r.perf is not None:
            rec = r.perf
            out.append(perf_pass.block(
                rec, perf_pass.previous(perf_pass.history(r.name), rec)))
        elif r.perf_note:
            out.append(r.perf_note)
    return "\n".join(out)


# -- the table ----------------------------------------------------------------


HEAD = (["board", "image", "headroom", "passed", "skipped", "failed"]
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
                    help="no perf stage after the suite")
    ap.add_argument("--build-only", action="store_true",
                    help="build each image and stop: no port, no flash, no "
                         "suite; with --all, every board the tree builds")
    ap.add_argument("--main", action="store_true",
                    help="build in the main checkout anyway")
    ap.add_argument("--logs", help="the log directory (default: one under "
                                   "$TMPDIR/board-pass)")
    return ap


def default_logdir():
    base = os.path.join(os.environ.get("TMPDIR", "/tmp"), "board-pass")
    return os.path.join(base, "%s-%s" % (os.path.basename(ROOT),
                                         time.strftime("%Y%m%d-%H%M%S")))


def resolve_ports(names, dirs):
    """{board: port} and the rows of boards that cannot be reached."""
    ports, stopped = {}, []
    for n in names:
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
    if a.build_only:
        ports, stopped = {n: None for n in names}, []
    else:
        ports, stopped = resolve_ports(names, dirs)
    logdir = a.logs or default_logdir()
    os.makedirs(logdir, exist_ok=True)
    print("board pass: %s  (logs: %s)" % (", ".join(names), logdir), flush=True)
    ctx = {"dirs": dirs, "ports": ports, "run": run, "logdir": logdir,
           "perf_lock": threading.Lock(),
           "suites": suites(ROOT, dirs)}
    todo = [n for n in names if n in ports]
    if MATCH_CONSOLE in todo and any(not board.is_console(dirs[n]) for n in todo) \
            and not a.build_only:
        ctx["match_done"] = threading.Event()
        ctx["match_lock"] = threading.Lock()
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
    if todo:
        with ThreadPoolExecutor(max_workers=len(todo)) as pool:
            for row in pool.map(lambda n: run_board(n, a, ctx), todo):
                rows[row.name] = row
    ordered = [rows[n] for n in names]
    ok = all(r.ok for r in ordered)
    wall = time.monotonic() - t0
    record(ordered, wall, web, ok)
    print(table(ordered))
    for r in ordered:
        if (r.note or r.failed) and r.logs:
            print("%s: %s" % (r.name, r.suite_log()))
    blocks = perf_blocks(ordered)
    if blocks:
        print(blocks)
    if any(r.perf is not None for r in ordered):
        print("perf ledger: `%s` writes docs/perf/ledger.md from these "
              "records; commit it when you choose"
              % perf_ledger.regen_command(protocol=perf_pass.AFTER_SUITE))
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
