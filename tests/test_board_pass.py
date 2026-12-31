"""`tools/board.py pass` with no board attached: the plan and its refusals,
the P4 builds' one-at-a-time slot, the table, read from fake step runs.

The steps are commands handed to a runner; here the runner is a fake that
records them, writes the junit XML a suite would, and holds a build long
enough to see what overlaps. The board dirs and suites are the tree's own.
"""

import contextlib
import json
import os
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import board                                                    # noqa: E402
import board_pass                                               # noqa: E402
import board_session                                            # noqa: E402
import perf_pass                                                # noqa: E402
import suite_counts                                             # noqa: E402

DIRS = board.boards()
CONSOLES = sorted(n for n in DIRS if board.is_console(DIRS[n]))


def args(*argv):
    return board_pass.parser().parse_args(list(argv))


# -- the plan ----------------------------------------------------------------


ZEROS = ["c3_zero", "xiao_zero"]


def test_every_board_toml_is_a_pass_target_with_a_capability_set():
    """No suite file to write for a new board: the one suite runs on every
    board the tree builds, by its id, over the set its board.toml gives."""
    import board_caps
    assert os.path.isdir(os.path.join(ROOT, board_pass.SUITE))
    assert os.path.isfile(os.path.join(ROOT, board_pass.PAIR))
    assert sorted(DIRS) == sorted(CONSOLES + ZEROS)
    for name in DIRS:
        assert board_pass.plan(args(name), DIRS, False) == [name]
        assert board_caps.caps(DIRS[name]) & {"handheld", "desktop", "headless"}, name


@pytest.mark.parametrize("argv, says", [
    ((), "which boards"),
    (("tdeck", "--all"), "not both"),
    (("nope",), "no board 'nope'"),
    (("tdeck", "--record", "-k", "wasm"), "--record appends the whole"),
    (("tdeck", "--record", "--no-perf"), "--record appends the whole"),
])
def test_a_pass_that_cannot_start_says_why(argv, says):
    with pytest.raises(board_pass.PassError, match=says):
        board_pass.plan(args(*argv), DIRS, main_checkout=False)


def test_all_is_every_console_board_and_never_the_zero():
    assert board_pass.plan(args("--all"), DIRS, False) == CONSOLES


def test_a_headless_board_with_a_suite_is_passed_by_name():
    assert board_pass.plan(args("xiao_zero", "c3_zero"), DIRS, False) == ["xiao_zero", "c3_zero"]


def test_the_main_checkout_is_refused_for_a_build_and_says_why():
    with pytest.raises(board_pass.PassError) as e:
        board_pass.plan(args("tdeck"), DIRS, main_checkout=True)
    assert "main checkout" in str(e.value)
    assert "overwrites" in str(e.value)
    assert "--main" in str(e.value)


def test_the_main_checkout_flashes_no_image_built_there_before():
    with pytest.raises(board_pass.PassError, match="built here last"):
        board_pass.plan(args("tdeck", "--skip-build"), DIRS, main_checkout=True)


@pytest.mark.parametrize("flag", ["--main", "--no-flash"])
def test_the_main_checkout_runs_what_builds_nothing_or_was_asked(flag):
    assert board_pass.plan(args("tdeck", flag), DIRS, main_checkout=True) == ["tdeck"]


def test_the_refusal_exits_2_before_touching_anything(capsys):
    calls = []
    rc = board_pass.main(["tdeck"], run=lambda *a, **k: calls.append(a),
                         dirs=DIRS, main_checkout=True)
    assert rc == 2 and calls == []
    assert "main checkout" in capsys.readouterr().err


def test_this_checkout_knows_whether_it_is_a_worktree():
    assert board_pass.in_main_checkout(ROOT) in (True, False)


def test_only_a_main_checkout_with_worktrees_is_refused_a_build(tmp_path):
    """A contributor's plain clone builds where it is (preflight's image lane
    runs there); the checkout worktrees hang off is every session's, so a
    build there is refused, and a worktree of it builds."""
    import subprocess

    def git(*a, cwd):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a],
                       cwd=cwd, check=True, capture_output=True)

    clone = tmp_path / "clone"
    clone.mkdir()
    git("init", "-q", cwd=clone)
    git("commit", "-q", "--allow-empty", "-m", "x", cwd=clone)
    assert board_pass.in_main_checkout(str(clone)) is False
    git("worktree", "add", "-q", str(tmp_path / "wt"), cwd=clone)
    assert board_pass.in_main_checkout(str(clone)) is True
    assert board_pass.in_main_checkout(str(tmp_path / "wt")) is False
    assert board_pass.in_main_checkout(str(tmp_path / "none")) is False


def test_board_py_hands_pass_to_the_pass(monkeypatch):
    got = []
    monkeypatch.setattr(board_pass, "main", lambda argv: got.append(argv) or 7)
    assert board.main(["pass", "tdeck", "-k", "wasm"]) == 7
    assert got == [["tdeck", "-k", "wasm"]]


# -- a pass, on fake steps ---------------------------------------------------


class FakeSteps:
    """The runner: records each command, holds builds, writes junit XML."""

    def __init__(self, fail=(), build_s=0.15, s3_barrier=None, build_rc=None,
                 build_barrier=None, links_nothing=(), no_shim=()):
        self.cmds = []
        self.no_shim = set(no_shim)     # boards whose C6 has no ESP-NOW
        self.links_nothing = set(links_nothing)    # boards whose build answers 0 and writes no image
        self.fail = dict(fail)
        self.build_s = build_s
        self.barrier = s3_barrier
        self.build_rc = build_rc or {}
        self.build_barrier = build_barrier
        self.web_rc = 0
        self.perf = {}                  # board -> the record its suite writes
        self.suite_at = {}              # board -> (start, end) of its suite
        self.suite_s = 0.0
        self.over = {}                  # board -> why its suite ended before its last check
        self.ran = {}                   # board -> the seconds its junit says its suite took
        self.live = {}
        self.peak = {}
        self.lock = threading.Lock()

    def builds(self):
        return [c[1] for c, _e in self.cmds if c[0] == "bash"]

    def chip_of(self, build_sh):
        for name, d in DIRS.items():
            if build_sh == os.path.join(d, "build.sh"):
                return name, board.board_file(d)["board"]["chip"]

    def __call__(self, cmd, log, env=None):
        with self.lock:
            self.cmds.append((list(cmd), env))
        with open(log, "a") as f:
            f.write("$ %s\n" % " ".join(cmd))
        if cmd[:2] == ["bash", board_pass.WEB_BUILD]:
            return self.web_rc
        if cmd[1:2] == [board_pass.BOARD_PY] and cmd[3] == "flash":
            with open(log, "a") as f:
                f.write("board flash: written in 0.0s\n")
            return 0
        if board_pass.C6_SHIM in cmd:
            with open(log, "a") as f:
                f.write("%s -> %s\n" % (board_pass.C6_SHIM,
                                        None if cmd[2] in self.no_shim else 5))
            return 0
        if cmd[0] == "bash":
            name, chip = self.chip_of(cmd[1])
            with self.lock:
                self.live[chip] = self.live.get(chip, 0) + 1
                self.peak[chip] = max(self.peak.get(chip, 0), self.live[chip])
            if chip == "esp32s3" and self.barrier is not None:
                self.barrier.wait()
            if self.build_barrier is not None:
                self.build_barrier.wait()
            time.sleep(self.build_s)
            with self.lock:
                self.live[chip] -= 1
            with open(log, "a") as f:
                f.write("App image: 3000000 bytes of a 4128768-byte ota_0 slot "
                        "-- 1128768 bytes headroom (1102 KB)\n")
            rc = self.build_rc.get(name, 0)
            if rc == 0 and name not in self.links_nothing:
                os.utime(board_pass.image_path(os.path.dirname(cmd[1])))
            return rc
        if "pytest" in cmd:
            xml = cmd[cmd.index("--junitxml") + 1]
            name = env["MOYBYTE_GLASS_BOARD"]
            if env.get("MOYBYTE_GLASS_PEER"):
                name += "+" + env["MOYBYTE_GLASS_PEER"]
            if env.get("MOYBYTE_GLASS_CHAOS"):
                name += ":chaos-" + env["MOYBYTE_GLASS_CHAOS"]
            t0 = time.monotonic()
            time.sleep(self.suite_s)
            self.suite_at[name] = (t0, time.monotonic())
            rec = self.perf.get(name)
            if rec is not None and "MOYBYTE_PERF_OUT" in env:
                with open(env["MOYBYTE_PERF_OUT"], "w") as f:
                    json.dump(rec, f)
            failing = self.fail.get(name, ())
            cases = ['<testcase classname="t" name="test_ok_%d"/>' % i
                     for i in range(3)]
            cases.append('<testcase classname="t" name="test_skip">'
                         '<skipped message="no"/></testcase>')
            cases += ['<testcase classname="t" name="%s"><failure message="x"/>'
                      '</testcase>' % n for n in failing]
            cases += ['<testcase classname="t" name="test_after"><skipped message="%s"/></testcase>'
                      % (suite_counts.NOT_RUN + self.over[name])] if name in self.over else []
            with open(xml, "w") as f:
                f.write('<testsuites><testsuite time="%s">%s</testsuite></testsuites>'
                        % (self.ran.get(name, 1.0), "".join(cases)))
            return suite_counts.ENDED if name in self.over else 1 if failing else 0
        return 0


@pytest.fixture
def bench(tmp_path, monkeypatch):
    """Every board on a fake port nobody holds, an image in dist, the build
    lock in tmp."""
    monkeypatch.setenv("MOYBYTE_LOCK_DIR", str(tmp_path / "locks"))
    monkeypatch.setenv("MOYBYTE_TIMINGS", str(tmp_path / "timings.csv"))
    monkeypatch.setenv("MOYBYTE_PERF_DIR", str(tmp_path / "perf"))
    monkeypatch.setenv("MOYBYTE_JUNIT_DIR", str(tmp_path / "junit"))
    image = tmp_path / "image.bin"
    image.write_bytes(b"\0")
    monkeypatch.setattr(board_pass, "image_path", lambda d: str(image))
    monkeypatch.setattr(board_pass, "image_stamp", lambda d: "c2d35a0c")
    monkeypatch.setattr(board_pass.board_flash, "refusal", lambda d, image_of, main: (
        "" if image_of == "c2d35a0c" else "another commit's image"))
    monkeypatch.setattr(board, "resolve", lambda n, dirs: ("/dev/fake-" + n, "t"))
    monkeypatch.setattr(board, "stable", lambda p: p)
    monkeypatch.setattr(board, "holders", lambda p: [])
    monkeypatch.setattr(board_pass.retro_bench, "trees", lambda: None)
    MIRROR.clear()

    @contextlib.contextmanager
    def mirror(log):
        MIRROR.append([time.monotonic()])
        yield None
        MIRROR[-1].append(time.monotonic())
    monkeypatch.setattr(board_pass, "serve_mirror", mirror)
    return tmp_path


# The bench's mirror: [up, down] for each the pass served.
MIRROR = []


def run_pass(bench, steps, *argv):
    return board_pass.main(list(argv) + ["--logs", str(bench / "logs")],
                           run=steps, dirs=DIRS, main_checkout=False)


def test_the_emulator_bench_s_modules_build_once_from_the_cache(bench, monkeypatch, capsys):
    """Once for the pass, for the chips of its consoles, before any board's
    build; a line where the sources are not here, and nothing is fetched; a
    build that fails is a row of its own and no board's."""
    def retro(steps):
        return [c for c, _e in steps.cmds if board_pass.RETRO_BENCH in c]
    steps = FakeSteps()
    assert run_pass(bench, steps, "tdeck", "p4", "c3_zero", "--no-perf") == 0
    assert retro(steps) == []
    assert "retro bench: not measured" in capsys.readouterr().out
    monkeypatch.setattr(board_pass.retro_bench, "trees", lambda: "/cache")
    steps = FakeSteps()
    assert run_pass(bench, steps, "tdeck", "cores3", "p4", "--no-perf") == 0
    assert [c[2:] for c in retro(steps)] == [["--build", "--chip", "esp32p4", "--chip", "esp32s3"]]
    for argv in (("c3_zero",), ("tdeck", "-k", "wasm"), ("tdeck", "--no-flash"),
                 ("tdeck", "--build-only")):
        steps = FakeSteps()
        run_pass(bench, steps, *argv, "--no-perf")
        assert retro(steps) == [], argv

    class Fails(FakeSteps):
        def __call__(self, cmd, log, env=None):
            return super().__call__(cmd, log, env) or int(board_pass.RETRO_BENCH in cmd)
    capsys.readouterr()
    assert run_pass(bench, Fails(), "tdeck", "--no-perf") == 1
    assert "retro build failed" in capsys.readouterr().out


def test_jet_is_built_while_the_boards_are(bench):
    """Once a pass, for the chips of its consoles, a build beside theirs, so
    no suite's board waits for it; not for a headless board, a -k run or a
    build alone; and one that fails fails no board."""
    def jet(steps):
        return [c[3:] for c, _e in steps.cmds if board_pass.JET_CART in c]
    both = ["--cart", "teapot", "--unsigned", "--chip", "esp32p4", "--native", "esp32p4",
            "--chip", "esp32s3", "--native", "esp32s3"]
    for argv, want in ((("tdeck", "cores3", "p4", "c3_zero"), [both]),
                       (("tdeck", "p4", "--no-flash"), [both]), (("c3_zero",), []),
                       (("tdeck", "-k", "wasm"), []), (("tdeck", "--build-only"), [])):
        steps = FakeSteps()
        run_pass(bench, steps, *argv, "--no-perf")
        assert jet(steps) == want, argv

    class Fails(FakeSteps):
        def __call__(self, cmd, log, env=None):
            return super().__call__(cmd, log, env) or int(board_pass.JET_CART in cmd)
    assert run_pass(bench, Fails(), "tdeck", "--no-perf") == 0


def test_every_board_builds_at_once(bench):
    """The configure lock lives in the build itself (esp32_build_lib.sh), so
    the pass holds none: the barrier breaks unless every console's build is in it
    at once."""
    steps = FakeSteps(build_barrier=threading.Barrier(len(CONSOLES), timeout=5))
    assert run_pass(bench, steps, "--all") == 0
    assert steps.peak == {"esp32p4": 3, "esp32s3": 3}


def test_the_wait_column_is_the_builds_own_wait_for_the_configure_lock(tmp_path):
    log = tmp_path / "build.log"
    log.write_text("== time: patches 0.1s\n== time: lock 12.5s\n"
                   "board pass: lost the component cache's lock; again\n"
                   "== time: lock 1m02s\n== time: configure 3.0s\n")
    assert board_pass.lock_wait(str(log)) == pytest.approx(74.5)
    assert board_pass.lock_wait(str(tmp_path / "none.log")) == 0.0


def test_each_step_gets_the_resolved_port_and_the_suite_its_variable(bench):
    steps = FakeSteps()
    assert run_pass(bench, steps, "tdeck", "-k", "wasm") == 0
    verbs = [c[3] for c, _e in steps.cmds if c[1:2] == [board_pass.BOARD_PY]]
    assert verbs[:2] == ["tail", "flash"] and "desk" in verbs
    for c, _e in steps.cmds:
        if c[1:2] == [board_pass.BOARD_PY]:
            assert c[-2:] == ["--port", "/dev/fake-tdeck"]
    suite = [(c, e) for c, e in steps.cmds if "pytest" in c]
    assert len(suite) == 3                  # the suite, then the chaos stage's two
    cmd, env = suite[0]
    assert board_pass.SUITE in cmd and cmd[-2:] == ["-k", "wasm"]
    assert env["MOYBYTE_GLASS_BOARD"] == "tdeck"
    assert env["MOYBYTE_GLASS_PORT"] == "/dev/fake-tdeck"
    assert "MOYBYTE_GLASS_PEER" not in env


def test_a_headless_board_is_flashed_reset_and_its_suite_run_and_nothing_else(bench):
    """A Zero answers no dev channel: no desk, add-on or shot,
    only the flash, the reset to its boot line and its suite on the port it
    was given, told where to write its record and which image it holds."""
    steps = FakeSteps()
    assert run_pass(bench, steps, "c3_zero", "--shot") == 0
    verbs = [c[3] for c, _e in steps.cmds if c[1:2] == [board_pass.BOARD_PY]]
    assert verbs == ["flash", "reboot"]
    suite = [(c, e) for c, e in steps.cmds if "pytest" in c]
    assert len(suite) == 1 and board_pass.SUITE in suite[0][0]
    env = suite[0][1]
    assert env["MOYBYTE_GLASS_BOARD"] == "c3_zero"
    assert env["MOYBYTE_GLASS_PORT"] == "/dev/fake-c3_zero"
    assert env["MOYBYTE_PERF_OUT"] == str(bench / "logs" / "c3_zero.perf.json")
    assert env["MOYBYTE_PERF_IMAGE"] == "c2d35a0c"


def test_a_zero_s_record_is_its_suite_s_appended_and_printed(bench, capsys):
    steps = FakeSteps()
    steps.perf["xiao_zero"] = perf_pass.record(
        "xiao_zero", {"zero live rtt median": perf_pass.metric(6.0, "ms", "lower", [5, 6, 7])},
        "c2d35a0c", protocol=perf_pass.protocol(perf_pass.PASS))
    assert run_pass(bench, steps, "xiao_zero", "c3_zero", "--record") == 0
    hist = perf_pass.history("xiao_zero")
    assert [r["metrics"]["zero live rtt median"]["value"] for r in hist] == [6.0]
    out = capsys.readouterr().out
    assert "xiao_zero perf" in out and "zero live rtt median" in out
    assert "c3_zero: the suite wrote no perf record" in out
    assert perf_pass.history("c3_zero") == []


def test_no_perf_tells_a_zero_s_suite_to_write_no_record(bench):
    steps = FakeSteps()
    assert run_pass(bench, steps, "c3_zero", "--no-perf") == 0
    env = [e for c, e in steps.cmds if "pytest" in c][0]
    assert "MOYBYTE_PERF_OUT" not in env


def test_every_suite_runs_at_once_the_zeros_with_the_consoles(bench):
    """No board waits on another's row: the Zeros' suites run while the
    T-Deck's does."""
    steps = FakeSteps()
    steps.suite_s = 0.2
    assert run_pass(bench, steps, "tdeck", "xiao_zero", "c3_zero", "--no-perf") == 0
    starts = [steps.suite_at[n][0] for n in ("tdeck",) + tuple(ZEROS)]
    ends = [steps.suite_at[n][1] for n in ("tdeck",) + tuple(ZEROS)]
    assert max(starts) < min(ends)


def test_the_chaos_stage_runs_the_chaos_checks_under_each_mode_after_the_suite(
        bench, capsys):
    """A board whose set has `caches` (every console) runs the suite again
    after it under each mode of the ledger's chaos lever, the same -k, a
    row each, and is left at its desk after each; a headless board takes
    no stage."""
    steps = FakeSteps()
    assert run_pass(bench, steps, "p4", "xiao_zero", "-k", "paint") == 0
    runs = [(c, e) for c, e in steps.cmds if "pytest" in c]
    p4 = [e.get("MOYBYTE_GLASS_CHAOS") for c, e in runs if e["MOYBYTE_GLASS_BOARD"] == "p4"]
    assert p4 == [None] + list(board_pass.CHAOS_MODES)
    assert all(c[-2:] == ["-k", "paint"] for c, _e in runs)
    assert not [e for c, e in runs if e["MOYBYTE_GLASS_BOARD"] == "xiao_zero"
                and e.get("MOYBYTE_GLASS_CHAOS")]
    p4_cmds = [c for c, e in steps.cmds
               if (e or {}).get("MOYBYTE_GLASS_BOARD") == "p4" or "/dev/fake-p4" in c]
    at = [i for i, c in enumerate(p4_cmds) if "pytest" in c]
    for i in at[1:]:
        assert p4_cmds[i + 1][3] == "desk", p4_cmds[i + 1]
    out = capsys.readouterr().out
    assert "p4:chaos-drop" in out and "p4:chaos-refuse" in out
    assert "xiao_zero:chaos" not in out


def test_a_failure_under_the_chaos_lever_fails_the_pass_and_names_its_row(bench, capsys):
    steps = FakeSteps(fail={"tdeck:chaos-refuse": ["test_the_pause_menu_holds_the_heap"]})
    assert run_pass(bench, steps, "tdeck", "--no-perf") == 1
    out = capsys.readouterr().out.splitlines()
    row = next(ln for ln in out if ln.startswith("tdeck:chaos-refuse "))
    assert row.split()[5] == "1" and row.endswith("test_the_pause_menu_holds_the_heap")
    assert any(ln.startswith("tdeck:chaos-refuse: ") and ln.endswith("tdeck.chaos-refuse.log")
               for ln in out)


def test_the_pair_stage_runs_each_zero_against_the_tdeck_after_every_suite(bench, capsys):
    """Once every board's own suite has ended, tests/glass/test_pair.py runs
    on each Zero with the T-Deck its peer, one Zero at a time, a row each."""
    steps = FakeSteps()
    steps.suite_s = 0.1
    assert run_pass(bench, steps, "tdeck", "xiao_zero", "c3_zero") == 0
    pairs = [(c, e) for c, e in steps.cmds if "pytest" in c and board_pass.PAIR in c]
    assert len(pairs) == 3
    for _c, e in pairs[:2]:
        assert e["MOYBYTE_GLASS_PEER"] == "tdeck"
        assert e["MOYBYTE_GLASS_PEER_PORT"] == "/dev/fake-tdeck"
    last_suite = max(steps.suite_at[n][1] for n in ("tdeck",) + tuple(ZEROS))
    (a0, a1), (b0, b1) = sorted(steps.suite_at[n + "+tdeck"] for n in ZEROS)
    assert last_suite <= a0 and a1 <= b0
    assert b1 <= steps.suite_at["xiao_zero+c3_zero"][0]    # the two Zeros' own pair, last
    out = capsys.readouterr().out
    assert "xiao_zero+tdeck" in out and "c3_zero+tdeck" in out


def test_the_mirror_is_the_pass_s_from_before_every_suite_to_after_the_pair_stage(bench):
    """The Zeros' suites run at once and load their pages' console from
    the one mirror on this machine, so the pass serves it around them all:
    one up before the first suite starts, down after the last pair ends."""
    steps = FakeSteps()
    steps.suite_s = 0.1
    assert run_pass(bench, steps, "tdeck", "xiao_zero", "c3_zero") == 0
    (t0, t1), = MIRROR
    spans = list(steps.suite_at.values())
    assert len(spans) == 8 and t0 <= min(a for a, _b in spans)   # the T-Deck's chaos two
    assert max(b for _a, b in spans) <= t1


def test_a_pass_with_no_suite_or_no_online_board_serves_no_mirror(bench, monkeypatch):
    assert run_pass(bench, FakeSteps(), "xiao_zero", "--build-only") == 0
    monkeypatch.setattr(board_pass.board_config, "web_console", lambda d: "addon")
    assert run_pass(bench, FakeSteps(), "tdeck", "--no-perf") == 0
    assert MIRROR == []


def test_the_mirror_s_port_is_the_one_the_images_name(monkeypatch):
    monkeypatch.setattr(board_pass.gen_web_blob, "lan_address", lambda: "10.0.0.5")
    monkeypatch.setenv("MOYBYTE_WEB_MIRRORS", "http://10.0.0.5:9000/console/ "
                       "https://os.moybyte.com/console/")
    assert board_pass.mirror_port() == 9000
    monkeypatch.setenv("MOYBYTE_WEB_MIRRORS", "https://os.moybyte.com/console/")
    assert board_pass.mirror_port() is None


def test_a_zero_alone_takes_no_pair_stage(bench, monkeypatch):
    monkeypatch.setenv("MOYBYTE_GLASS_PEER", "tdeck")
    steps = FakeSteps()
    assert run_pass(bench, steps, "c3_zero") == 0
    for c, e in steps.cmds:
        if "pytest" in c:
            assert board_pass.PAIR not in c and "MOYBYTE_GLASS_PEER" not in e


def test_two_zeros_pair_with_each_other_with_no_console_in_the_pass(bench, capsys):
    steps = FakeSteps()
    assert run_pass(bench, steps, "xiao_zero", "c3_zero") == 0
    (pair,) = [e for c, e in steps.cmds if "pytest" in c and board_pass.PAIR in c]
    assert (pair["MOYBYTE_GLASS_BOARD"], pair["MOYBYTE_GLASS_PEER"]) == ("xiao_zero", "c3_zero")
    assert pair["MOYBYTE_GLASS_PEER_PORT"] == "/dev/fake-c3_zero"
    assert not [c for c, _e in steps.cmds if "desk" in c]      # neither has a desk to go to
    assert "xiao_zero+c3_zero" in capsys.readouterr().out


def test_without_the_tdeck_the_zeros_pair_with_the_next_console_present(bench, capsys):
    """Every pass with a Zero and a console runs the pair stage: the T-Deck
    where it is in the pass, else the first of PAIR_CONSOLES that is."""
    steps = FakeSteps()
    assert run_pass(bench, steps, "p4", "cores3", "c3_zero", "--no-perf") == 0
    pairs = [e for c, e in steps.cmds if "pytest" in c and board_pass.PAIR in c]
    assert [e["MOYBYTE_GLASS_PEER"] for e in pairs] == ["cores3"]
    assert pairs[0]["MOYBYTE_GLASS_PEER_PORT"] == "/dev/fake-cores3"
    assert "c3_zero+cores3" in capsys.readouterr().out


def test_the_pair_console_is_the_first_whose_suite_ran_and_whose_radio_carries_the_link(tmp_path):
    row = board_pass.Row
    ran, built = row("x"), row("x")
    ran.passed = 3

    def pick(rows, **steps):
        ctx = {"dirs": DIRS, "ports": {n: "/dev/fake-" + n for n in rows},
               "run": FakeSteps(**steps), "logdir": str(tmp_path)}
        return board_pass.pair_console(rows, ctx)
    assert pick({"p4": ran, "cores3": ran, "tdeck": ran}) == ("tdeck", {})
    assert pick({"p4": ran, "tdeck": built, "guition_s3": ran}) == ("guition_s3", {})
    assert pick({"p4": ran, "c3_zero": ran}) == ("p4", {})
    assert pick({"tdeck": built, "xiao_zero": ran}) == (None, {})
    lacks = {"p4": "its C6 has no ESP-NOW"}
    assert pick({"p4": ran, "guition_p4": ran}, no_shim=("p4",)) == ("guition_p4", lacks)
    assert pick({"p4": ran}, no_shim=("p4",)) == (None, lacks)


def test_a_console_whose_c6_does_not_answer_is_passed_over(tmp_path):
    def run(cmd, log, env=None):
        with open(log, "a") as f:
            f.write("%s -> ERR no reply\n" % board_pass.C6_SHIM)
        return 1
    ctx = {"dirs": DIRS, "ports": {"p4": "/dev/fake-p4"}, "run": run, "logdir": str(tmp_path)}
    assert board_pass.link_lack("p4", ctx) == "its C6 did not answer"


def test_a_pass_whose_consoles_have_no_link_says_so_and_runs_no_pair(bench, capsys):
    """The Guition P4's C6 runs its vendor's slave: a Zero beside it alone
    has nobody to play, which is a line of the pass and no failure."""
    steps = FakeSteps(no_shim=("guition_p4",))
    assert run_pass(bench, steps, "guition_p4", "c3_zero", "--no-perf") == 0
    assert not [c for c, _e in steps.cmds if "pytest" in c and board_pass.PAIR in c]
    said = capsys.readouterr().out
    assert "pair stage: not run for c3_zero" in said
    assert "guition_p4, its C6 has no ESP-NOW" in said


def test_every_console_with_the_netplay_core_is_a_pair_console():
    """A console board added to the tree plays the Zeros' page unless the
    list says otherwise: every console with `play` is in it, and nothing else."""
    import board_caps
    play = sorted(n for n, d in DIRS.items()
                  if board.is_console(d) and "play" in board_caps.caps(d))
    assert sorted(board_pass.PAIR_CONSOLES) == play


def test_every_console_is_put_at_volume_0_before_its_flash_and_around_its_suite(bench):
    """Before the flash, so no reset of the pass plays the boot chime (the
    console keeps its volume for the kernel's next boot); and before and
    after the suite."""
    steps = FakeSteps()
    run_pass(bench, steps, "tdeck", "guition_s3")
    for name in ("tdeck", "guition_s3"):
        mine = [c for c, _e in steps.cmds if c[1:2] == [board_pass.BOARD_PY] and c[2] == name]
        verbs = [c[3] for c in mine]
        assert verbs.index("tail") < verbs.index("flash")
        assert sum("vol 0" in c for c in mine) == 3


def test_a_console_s_screen_is_dimmed_for_its_suite_and_put_back(bench):
    steps = FakeSteps()
    run_pass(bench, steps, "tdeck")
    cmds = [c for c, _e in steps.cmds]
    dim = next(i for i, c in enumerate(cmds) if board_pass.DIM in c)
    suite = next(i for i, c in enumerate(cmds) if "pytest" in c)
    back = next(i for i, c in enumerate(cmds) if board_pass.UNDIM in c)
    assert dim < suite < back

    class Store(dict):
        def set(self, key, value):
            self[key] = value

    class Layer:
        now = 5

        def level(self, key):
            return self.now, 0, 7

        def set_level(self, key, value):
            self.now = value

    class WS:
        system, settings_layer = Store(), Layer()
    for _ in range(2):              # a pass that died, and the next
        eval(board_pass.DIM, {"ws": WS})
        assert WS.settings_layer.now == 0
    eval(board_pass.UNDIM, {"ws": WS})
    assert WS.settings_layer.now == 5
    eval(board_pass.UNDIM, {"ws": WS})
    assert WS.settings_layer.now == 5


def test_the_browser_console_is_built_once_before_any_image(bench):
    steps = FakeSteps()
    assert run_pass(bench, steps, "tdeck", "guition_s3") == 0
    assert steps.builds()[0] == board_pass.WEB_BUILD
    assert steps.builds().count(board_pass.WEB_BUILD) == 1
    assert len(steps.builds()) == 3


def test_a_failed_browser_build_stops_every_board_that_builds(bench, capsys):
    steps = FakeSteps()
    steps.web_rc = 2
    assert run_pass(bench, steps, "tdeck", "p4") == 1
    assert steps.builds() == [board_pass.WEB_BUILD]
    out = capsys.readouterr().out
    assert out.count("web build failed (web.build.log)") == 2


def test_skip_build_flashes_and_no_flash_only_runs_the_suite(bench):
    steps = FakeSteps()
    run_pass(bench, steps, "tdeck", "--skip-build", "--image-of", "c2d35a0c")
    assert not [c for c, _e in steps.cmds if c[0] == "bash"]
    flash, = [c for c, _e in steps.cmds if "flash" in c]
    assert flash[flash.index("--image-of") + 1] == "c2d35a0c"
    steps = FakeSteps()
    run_pass(bench, steps, "tdeck", "--no-flash")
    assert not [c for c, _e in steps.cmds if c[0] == "bash" or "flash" in c]
    assert [c for c, _e in steps.cmds if "pytest" in c]


@pytest.mark.parametrize("flags", [("--no-flash",),
                                   ("--skip-build", "--image-of", "c2d35a0c")])
@pytest.mark.parametrize("page", ["online", "addon"])
def test_a_console_restarts_once_its_light_is_down(bench, monkeypatch, flags, page):
    """What a script left on it goes, and the settings page the light loaded:
    the suite's start probe measures the heap of a console at rest, flashed
    or not, its browser console online or an add-on of its own."""
    monkeypatch.setattr(board_pass.board_config, "web_console", lambda d: page)
    steps = FakeSteps()
    run_pass(bench, steps, "tdeck", *flags)
    verbs = [c[3] if c[1:2] == [board_pass.BOARD_PY] else "suite" for c, _e in steps.cmds
             if c[1:2] == [board_pass.BOARD_PY] or "pytest" in c]
    verbs = verbs[verbs.index("desk"):verbs.index("suite")]
    assert verbs[:2] == ["desk", "py"] and "reboot" in verbs[2:4], verbs
    assert not {"py", "addon"} & set(verbs[verbs.index("reboot"):]), verbs


def test_build_only_builds_every_board_the_zero_too_and_touches_no_port(bench, monkeypatch):
    monkeypatch.setattr(board, "resolve", lambda n, dirs: pytest.fail("resolved a port"))
    steps = FakeSteps()
    assert run_pass(bench, steps, "--all", "--build-only") == 0
    built = [b for b in steps.builds() if b != board_pass.WEB_BUILD]
    assert sorted(built) == sorted(os.path.join(d, "build.sh") for d in DIRS.values())
    assert "xiao_zero" in DIRS
    assert [c for c, _e in steps.cmds if c[0] != "bash"] == []


def test_build_only_fails_on_a_failed_build(bench, capsys):
    steps = FakeSteps(build_rc={"xiao_zero": 2})
    assert run_pass(bench, steps, "--all", "--build-only") == 1
    assert "build failed (xiao_zero.build.log)" in capsys.readouterr().out


def test_a_build_that_writes_no_image_fails_and_reports_none_built(bench, capsys):
    """A build that answers 0 but leaves dist/'s image as it was (older than
    the build) is a failure naming its board, never the last image's commit."""
    image = bench / "image.bin"
    os.utime(image, (time.time() - 3600, time.time() - 3600))
    steps = FakeSteps(links_nothing={"guition_s3"})
    assert run_pass(bench, steps, "guition_s3", "--build-only") == 1
    out = capsys.readouterr().out
    assert "no image built" in out and "guition_s3.build.log" in out
    assert "c2d35a0c" not in out


@pytest.mark.parametrize("flag", [("--skip-build",), ("--no-flash",), ("--shot",), ("-k", "x")])
def test_build_only_takes_no_other_step(flag):
    with pytest.raises(board_pass.PassError, match="builds, and nothing else"):
        board_pass.plan(args("--all", "--build-only", *flag), DIRS, main_checkout=False)


def test_build_only_is_refused_in_the_main_checkout():
    with pytest.raises(board_pass.PassError, match="main checkout"):
        board_pass.plan(args("--all", "--build-only"), DIRS, main_checkout=True)


def test_shot_takes_one_picture_a_board_at_the_end(bench):
    steps = FakeSteps()
    run_pass(bench, steps, "tdeck", "--shot")
    shots = [c for c, _e in steps.cmds if "shot" in c]
    assert len(shots) == 1 and shots[0][4].endswith("tdeck.png")
    assert steps.cmds[-1][0] == shots[0]


def test_the_table_has_one_row_a_board_with_the_failures_by_name(bench, capsys):
    steps = FakeSteps(fail={"p4": ["test_wasm_runs"]})
    assert run_pass(bench, steps, "tdeck", "p4") == 1
    out = capsys.readouterr().out.splitlines()
    head = out.index(next(ln for ln in out if ln.startswith("board  ")))
    assert out[head].split()[:6] == ["board", "image", "headroom", "passed",
                                     "skipped", "failed"]
    rows = {ln.split()[0]: ln.split() for ln in out[head + 1:head + 7]}
    assert rows["tdeck"][1:6] == ["c2d35a0c", "1102", "KB", "3", "1"]
    assert rows["p4"][5:7] == ["1", "1"] and rows["p4"][-1] == "test_wasm_runs"
    assert any(ln.startswith("p4: ") and ln.endswith("p4.suite.log")
               for ln in out)


def test_the_table_says_where_each_boards_time_went_and_the_log_keeps_it(
        bench, capsys):
    steps = FakeSteps(fail={"p4": ["test_wasm_runs"]})
    run_pass(bench, steps, "tdeck", "p4")
    out = capsys.readouterr().out.splitlines()
    head = next(ln for ln in out if ln.startswith("board  ")).split()
    assert head[6:13] == ["not-run", "wait", "build", "flash", "boot", "suite", "total"]
    rows = {ln.split()[0]: ln.split() for ln in out
            if ln.split()[:1] in (["tdeck"], ["p4"])}
    assert rows["tdeck"][9:14] != ["-"] * 5      # build..total all timed
    assert out[-1].startswith("board pass: wall ")
    assert "browser console build" in out[-1]
    import timings
    got = {(r["tool"], r["lane"], r["status"])
           for r in timings.read(str(bench / "timings.csv"))}
    assert {("pass", "pass", "fail"), ("pass", "pass/web", "fail"),
            ("pass", "tdeck", "ok"), ("pass", "tdeck/build", "ok"),
            ("pass", "tdeck/flash", "ok"), ("pass", "tdeck/boot", "ok"),
            ("pass", "tdeck/suite", "ok"),
            ("pass", "p4", "fail"),
            ("pass", "p4/wait", "fail")} <= got


def test_a_suite_that_ended_is_said_with_its_reason_and_its_board_s_later_stages_are_left_out(
        bench, capsys):
    """One failure, the rest not run: never green, and no chaos rows that say it again."""
    steps = FakeSteps(fail={"p4": ["test_b"]})
    steps.over = {"p4": "the console did not come back"}
    assert run_pass(bench, steps, "tdeck", "p4") == 1
    out = capsys.readouterr().out
    row = next(ln for ln in out.splitlines() if ln.startswith("p4 "))
    assert row.split()[4:8] == ["3", "1", "1", "1"] and row.endswith("the console did not come back")
    assert "tdeck:chaos-drop" in out and "p4:chaos" not in out


@pytest.mark.parametrize("rc", [2, 3, 4, -9])
def test_a_suite_pytest_did_not_finish_is_never_green(tmp_path, rc):
    """An interrupted run's XML holds only the checks that passed before."""
    xml = tmp_path / "j.xml"
    xml.write_text('<testsuites><testsuite><testcase name="a"/></testsuite></testsuites>')
    row = board_pass.Row("p4")
    board_pass.count_suite(row, str(xml), rc, "p4.suite.log", False)
    assert row.passed == 1 and not row.ok and "ended early" in row.note


def test_the_flash_column_is_the_write_and_the_boot_column_the_rest(tmp_path):
    log = tmp_path / "flash.log"
    log.write_text("old run\nboard flash: written in 9.0s\n")
    start = log.stat().st_size
    with open(log, "a") as f:
        f.write("esptool...\nboard flash: written in 21.5s\ndesk\n")
    assert board_pass.flash_split(str(log), start, 60.0) == (21.5, 38.5)
    assert board_pass.flash_split(str(log), log.stat().st_size, 5.0) == (5.0, None)


def test_a_failed_build_stops_its_board_and_names_its_log(bench, capsys):
    steps = FakeSteps(build_rc={"tdeck": 2})
    assert run_pass(bench, steps, "tdeck", "guition_s3") == 1
    out = capsys.readouterr().out
    assert "build failed (tdeck.build.log)" in out
    assert not [c for c, _e in steps.cmds if c[2:3] == ["tdeck"]]
    assert [c for c, _e in steps.cmds if c[2:3] == ["guition_s3"]]


def test_a_held_port_skips_its_board_and_names_the_holder(bench, monkeypatch,
                                                          capsys):
    monkeypatch.setattr(board, "holders", lambda p: (
        [(4242, "python -m pytest tests/glass")]
        if p.endswith("p4") else []))
    steps = FakeSteps()
    assert run_pass(bench, steps, "tdeck", "p4") == 1
    assert "port held by pid 4242" in capsys.readouterr().out
    assert not [c for c, _e in steps.cmds if "p4" in c[2:3]]


def test_a_board_in_another_session_is_skipped_and_its_holder_named(
        bench, capsys):
    import subprocess
    other = subprocess.Popen(
        [sys.executable, "-c", "import sys, time; sys.path.insert(0, %r)\n"
         "import board_session\n"
         "with board_session.take('p4', 'a worker on p4'):\n"
         "    print('held', flush=True); time.sleep(60)"
         % os.path.join(ROOT, "tools")],
        stdout=subprocess.PIPE, text=True,
        env={k: v for k, v in os.environ.items()
             if k != board_session.ENV})
    try:
        assert other.stdout.readline().strip() == "held"
        steps = FakeSteps()
        assert run_pass(bench, steps, "tdeck", "p4") == 1
        out = capsys.readouterr().out
        assert "in a session: pid %d, a worker on p4" % other.pid in out
        assert not [c for c, _e in steps.cmds if "p4" in c[2:3]]
        assert [c for c, _e in steps.cmds if c[2:3] == ["tdeck"]]
    finally:
        other.kill()
        other.wait()


def test_what_a_pass_starts_runs_inside_its_boards_sessions(bench):
    seen = []

    class Inside(FakeSteps):
        def __call__(self, cmd, log, env=None):
            seen.append((env or os.environ).get(board_session.ENV, ""))
            return super().__call__(cmd, log, env)
    run_pass(bench, Inside(), "tdeck")
    assert seen and all("tdeck=" in s for s in seen)
    assert board_session.ENV not in os.environ


def test_a_suite_past_its_target_is_flagged_and_one_within_it_is_not(bench, capsys):
    steps = FakeSteps()
    steps.ran = {"tdeck": 16 * 60 + 9.0, "p4": 9 * 60.0}
    assert run_pass(bench, steps, "tdeck", "p4") == 0
    out = capsys.readouterr().out
    rows = {ln.split()[0]: ln for ln in out.splitlines() if ln.split()[:1] in (["tdeck"], ["p4"])}
    assert "!" in rows["tdeck"] and "!" not in rows["p4"], out
    assert "tdeck: its suite ran 16m09s, past its target 15m" in out, out
    assert "p4: its suite ran" not in out


def test_a_k_run_is_never_held_to_the_target(bench, capsys):
    steps = FakeSteps()
    steps.ran = {"tdeck": 3600.0}
    run_pass(bench, steps, "tdeck", "-k", "wasm")
    assert "past its target" not in capsys.readouterr().out


def test_a_suite_that_never_ran_says_so(bench, capsys):
    class NoXml(FakeSteps):
        def __call__(self, cmd, log, env=None):
            return 1 if "pytest" in cmd else super().__call__(cmd, log, env)
    assert run_pass(bench, NoXml(), "tdeck") == 1
    assert "suite did not run" in capsys.readouterr().out


# -- what a pass reads --------------------------------------------------------


def test_headroom_is_the_last_one_the_build_printed(tmp_path):
    log = tmp_path / "b.log"
    log.write_text("App image: 1 bytes of a 2-byte ota_0 slot -- 2048 bytes "
                   "headroom (2 KB)\nApp image: 1 bytes of a 2-byte ota_0 slot "
                   "-- 1536000 bytes headroom (1500 KB)\n")
    assert board_pass.headroom_of(str(log)) == "1500 KB"
    assert board_pass.headroom_of(str(tmp_path / "none.log")) == "-"


def test_each_suite_s_junit_is_kept_by_board_and_a_k_run_is_marked(bench):
    run_pass(bench, FakeSteps(), "tdeck", "p4", "--no-perf")
    run_pass(bench, FakeSteps(), "tdeck", "--no-perf", "-k", "ok")
    kept = {b: sorted(os.listdir(bench / "junit" / b)) for b in ("tdeck", "p4")}
    assert len(kept["tdeck"]) == 2 and len(kept["p4"]) == 1, kept
    assert [n.endswith("_k.xml") for n in kept["tdeck"]].count(True) == 1
    xml = bench / "junit" / "p4" / kept["p4"][0]
    assert suite_counts.junit_counts(str(xml)).passed == 3


def test_junit_counts_errors_as_failures(tmp_path):
    xml = tmp_path / "j.xml"
    xml.write_text('<testsuites><testsuite><testcase name="a"/>'
                   '<testcase name="b"><error message="setup"/></testcase>'
                   '<testcase name="c"><skipped/></testcase>'
                   '</testsuite></testsuites>')
    assert suite_counts.junit_counts(str(xml))[:4] == (1, 1, 1, ["b"])
    assert suite_counts.junit_counts(str(tmp_path / "missing.xml")) is None


class RaceOnce(FakeSteps):
    """The first build of `name` loses the component cache's lock (or fails
    for another reason, `why`); every later one passes."""

    def __init__(self, name, why=board_pass.LOST_RACE):
        super().__init__()
        self.name, self.why, self.builds = name, why, 0

    def __call__(self, cmd, log, env=None):
        if (cmd[0] == "bash" and cmd[1] != board_pass.WEB_BUILD
                and self.chip_of(cmd[1])[0] == self.name):
            self.builds += 1
            if self.builds == 1:
                with open(log, "a") as f:
                    f.write("fatal: Unable to create '/x/%s\n" % self.why)
                return 2
        return super().__call__(cmd, log, env)


def test_a_build_that_lost_the_cache_lock_runs_again(bench, monkeypatch):
    monkeypatch.setattr(board_pass, "RETRY_PAUSE_S", (0, 0))
    steps = RaceOnce("p4")
    assert run_pass(bench, steps, "p4", "tdeck") == 0
    assert steps.builds == 2


def test_a_build_that_failed_for_itself_is_not_run_again(bench, monkeypatch):
    monkeypatch.setattr(board_pass, "RETRY_PAUSE_S", (0, 0))
    steps = RaceOnce("p4", why="error: 'x' undeclared")
    assert run_pass(bench, steps, "p4") == 1
    assert steps.builds == 1


# -- the suite's perf record -------------------------------------------------


def test_every_suite_is_told_where_to_write_its_record(bench):
    """A console's suite writes its record as a Zero's does, where the pass
    says, with the stamp of the image it flashed; there is no stage after
    it."""
    steps = FakeSteps()
    run_pass(bench, steps, "tdeck", "p4")
    for name in ("tdeck", "p4"):
        env = next(e for c, e in steps.cmds
                   if "pytest" in c and e["MOYBYTE_GLASS_BOARD"] == name)
        assert env["MOYBYTE_PERF_OUT"] == str(bench / "logs" / ("%s.perf.json" % name))
        assert env["MOYBYTE_PERF_IMAGE"] == "c2d35a0c"
    assert not [c for c, _e in steps.cmds if any("perf_pass" in w for w in c)]


def test_no_perf_tells_every_suite_to_write_no_record(bench, capsys):
    steps = FakeSteps()
    run_pass(bench, steps, "tdeck", "--no-perf")
    env = [e for c, e in steps.cmds if "pytest" in c][0]
    assert "MOYBYTE_PERF_OUT" not in env
    assert " perf  (" not in capsys.readouterr().out


def _rec(board, commit, fps, frame, start=perf_pass.PASS, date="2026-11-15T10:00:00"):
    return perf_pass.record(board, {
        "Brick Siege fps": perf_pass.metric(fps, "fps", perf_pass.HIGHER,
                                            [fps, fps, fps]),
        "Brick Siege frame": perf_pass.metric(frame, "ms", perf_pass.LOWER,
                                              [frame, frame]),
    }, commit, tree="t", date=date, secs=150.0,
        protocol=perf_pass.protocol(start))


def test_the_perf_block_prints_under_the_table_against_the_gates_baseline(
        bench, capsys):
    """Under --record the suite's record is appended, and its block set
    beside the median of the board's last runs; a metric past its band
    fails the pass and is named on its board's row."""
    for i, c in enumerate(("a1", "a2", "a3", "a4", "a5")):
        perf_pass.append(_rec("tdeck", c * 4, 60.0, 8.0, date="2026-11-1%dT10:00:00" % i))
    steps = FakeSteps()
    steps.perf["tdeck"] = _rec("tdeck", "c2d35a0c", 45.0, 12.0, date="2026-11-20T10:00:00")
    assert run_pass(bench, steps, "tdeck", "--record") == 1
    assert [r["commit"] for r in perf_pass.history("tdeck")][-1] == "c2d35a0c"
    out = capsys.readouterr().out.splitlines()
    row = next(ln for ln in out if ln.startswith("tdeck "))
    assert row.endswith("perf WORSE: Brick Siege fps, Brick Siege frame"), row
    assert out.index(next(ln for ln in out if ln.startswith("board  "))) < \
        out.index(next(ln for ln in out if ln.startswith("tdeck perf  (")))
    head = next(ln for ln in out if ln.startswith("tdeck perf  ("))
    assert "vs the median of its last 5 pass runs" in head
    fps = next(ln for ln in out if ln.lstrip().startswith("Brick Siege fps"))
    assert "-25.0%" in fps and fps.endswith("<<< WORSE")
    frame = next(ln for ln in out if ln.lstrip().startswith("Brick Siege frame"))
    assert "+50.0%" in frame and frame.endswith("<<< WORSE")
    assert out[-1].startswith("board pass: wall ")


def test_a_warming_board_says_so_and_flags_nothing(bench, capsys):
    perf_pass.append(_rec("tdeck", "aaaaaaaa", 60.0, 8.0))
    perf_pass.append(_rec("tdeck", "bbbbbbbb", 90.0, 4.0, start=perf_pass.AFTER_SUITE))
    steps = FakeSteps()
    steps.perf["tdeck"] = _rec("tdeck", "c2d35a0c", 30.0, 16.0, date="2026-11-20T10:00:00")
    run_pass(bench, steps, "tdeck")
    out = capsys.readouterr().out
    head = next(ln for ln in out.splitlines() if ln.startswith("tdeck perf  ("))
    assert "warming: 1 earlier pass run at other commits" in head
    assert "WORSE" not in out


def test_a_suite_that_wrote_no_record_says_so(bench, capsys):
    run_pass(bench, FakeSteps(), "tdeck")
    out = capsys.readouterr().out
    assert "tdeck: the suite wrote no perf record (tdeck.suite.log)" in out


def test_a_failing_suites_log_is_still_the_one_named(bench, capsys):
    steps = FakeSteps(fail={"tdeck": ["test_x"]})
    run_pass(bench, steps, "tdeck")
    out = capsys.readouterr().out.splitlines()
    assert any(ln.startswith("tdeck: ") and ln.endswith("tdeck.suite.log")
               for ln in out)


def test_board_py_hands_perf_baseline_to_the_perf_tool(monkeypatch):
    got = []
    monkeypatch.setattr(perf_pass, "main", lambda argv: got.append(argv) or 3)
    assert board.main(["perf-baseline", "tdeck"]) == 3
    assert got == [["tdeck"]]


def test_only_a_record_pass_appends_and_every_pass_prints_its_gate(bench, capsys):
    """Only the landing pass (`--record`) adds to a board's history (owner,
    2026-12-05): a worker's pass gates against it and prints the verdict,
    and adds nothing."""
    for i, c in enumerate(("a1", "a2", "a3", "a4", "a5")):
        perf_pass.append(_rec("tdeck", c * 4, 60.0, 8.0, date="2026-11-1%dT10:00:00" % i))
    steps = FakeSteps()
    steps.perf["tdeck"] = _rec("tdeck", "c2d35a0c", 60.0, 8.0, date="2026-11-20T10:00:00")
    assert run_pass(bench, steps, "tdeck") == 0
    assert len(perf_pass.history("tdeck")) == 5
    out = capsys.readouterr().out
    assert "vs the median of its last 5 pass runs" in out
    assert run_pass(bench, steps, "tdeck", "--record") == 0
    assert len(perf_pass.history("tdeck")) == 6


def test_a_metric_the_suite_failed_and_one_lost_are_named_on_the_row(bench, capsys):
    for i, c in enumerate(("a1", "a2", "a3", "a4", "a5")):
        perf_pass.append(_rec("tdeck", c * 4, 60.0, 8.0, date="2026-11-1%dT10:00:00" % i))
    rec = _rec("tdeck", "c2d35a0c", 60.0, 8.0, date="2026-11-20T10:00:00")
    del rec["metrics"]["Brick Siege frame"]
    rec["errors"] = {"Brick Siege": "the cart never drew"}
    rec["worse"] = ["window drag fps"]
    steps = FakeSteps()
    steps.perf["tdeck"] = rec
    assert run_pass(bench, steps, "tdeck") == 1
    out = capsys.readouterr().out.splitlines()
    row = next(ln for ln in out if ln.startswith("tdeck "))
    assert row.endswith("perf WORSE: window drag fps, Brick Siege frame"), row
    lost = next(ln for ln in out if ln.lstrip().startswith("Brick Siege frame"))
    assert lost.endswith("<<< LOST: measured nothing")


def test_the_browsers_a_check_paired_go_and_a_person_s_stay():
    """BROWSERS_OFF takes what a headless Chrome (by the name page_tail.js
    gives it) and the bench client paired, whatever ended the check."""
    import types
    kept = [("a1", 1, 1, "Chrome on Linux"), ("b2", 2, 2, "Headless Chrome on Linux"),
            ("c3", 3, 3, "zbench"), ("d4", 4, 4, "Safari on iOS"), ("e5", 5, 5, "A browser"),
            ("f6", 6, 6, "Headless Chromecast"), ("a7", 7, 7, "My zbench")]
    web = types.SimpleNamespace(
        browsers=lambda: list(kept),
        forget=lambda kid: [kept.remove(k) for k in list(kept) if k[0] == kid] and 1 or 0)
    ws = types.SimpleNamespace(webhost=web)
    assert eval(board_pass.BROWSERS_OFF, {"ws": ws}) == 2
    assert [k[0] for k in kept] == ["a1", "d4", "e5", "f6", "a7"]
    with open(os.path.join(ROOT, "firmware/web_runner/page_tail.js"), encoding="utf-8") as f:
        assert '"Headless Chrome"' in f.read()
