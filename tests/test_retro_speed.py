"""The speed table's tool (tools/retro_speed.py): how a run's log is summed,
what a game's file may say, what is pushed, and the table made of it."""

import json
import os
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import retro_bench  # noqa: E402
import retro_speed as rs  # noqa: E402

LOG = ["[gbc] 60 s", "gbc: 300 frames, 100 drawn in 9000 ms", "gbc: 300 frames, 150 drawn in 5000 ms",
       "nes: 300 frames, 300 drawn in 1000 ms", "stderr gbc: 303 frames, 151 drawn in 5050 ms"]


def test_a_window_is_the_lines_that_began_in_it():
    assert rs.speed(LOG, "gbc") == (60.0, 30.0, 10.1)
    assert rs.speed(LOG, "nes") is None         # its one line began before the window
    assert rs.speed([], "ps1") is None
    for e in retro_bench.BENCH:                 # every system of the bench is read
        line = "%s: 300 frames, 150 drawn in 5000 ms" % e["system"]
        assert rs.speed([line] * 2, e["system"]) == (60.0, 30.0, 5.0)


def test_each_module_logs_the_line_the_tool_reads():
    """The three with a frontend of their own name themselves; the rest
    through moy_sdl.c take the core's name."""
    port = os.path.join(ROOT, "experiments", "retro_go", "port")
    for name, who in (("gba.c", '"gba: '), ("gen.c", '"gen: '), ("ps1.c", '"ps1: '),
                      ("moy_sdl.c", 'MOY_RG_CORE ": ')):
        text = open(os.path.join(port, name), encoding="utf-8").read()
        assert who + "%u frames, %u drawn in %u ms" in text, name
        assert "#ifndef STATS_FRAMES" in text, name


def test_a_game_of_ones_own_is_named_by_its_kind(tmp_path):
    own = tmp_path / "games.json"
    own.write_text(json.dumps({"gen": [
        {"rom": "/x/Some Name.MD", "kind": "a platformer", "hold": ["right"]},
        {"rom": "/x/b.md", "kind": "a heavy one", "from": 90, "psram": True}]}))
    got = rs.games(str(own))
    assert sorted(got) == sorted(e["system"] for e in retro_bench.BENCH)
    one, two, last = got["gen"]
    assert one["kind"] == "a platformer" and one["hold"] == ["right"] and not one["psram"]
    assert two["from"] == 90 and two["psram"] and two["own"]
    assert last["kind"].startswith("homebrew: ") and not last["own"]
    assert [(g["kind"], g["apart"]) for g in got["gbc"]] == [("homebrew: ucity.gbc", False)]
    assert got["nes"][0]["apart"]
    assert rs.name_of(one["rom"]) == "speed.gen" and rs.kept_name(one["rom"]) == "Some Name.gen"
    own.write_text('{"gen": [{"rom": "/x/Some Name.md"}]}')
    with pytest.raises(SystemExit, match="kind"):
        rs.games(str(own))


def _built(tmp_path, monkeypatch, names):
    src = tmp_path / "retro_go.moy"
    src.mkdir()
    for n in ("main.wasm", "SOURCE.txt", "LICENSES.txt"):
        (src / n).write_bytes(b"x")
    shutil.copy(os.path.join(retro_bench.CART, "manifest.json"), src)
    monkeypatch.setattr(retro_bench, "CART", str(src))
    monkeypatch.setattr(rs, "OUT", str(tmp_path / "build"))
    out = tmp_path / "build" / "stats"
    out.mkdir(parents=True)
    for n in names:
        (out / n).write_bytes(b"signed")


def test_the_cart_pushed_is_its_own_with_what_the_chip_runs(tmp_path, monkeypatch):
    _built(tmp_path, monkeypatch, ["main.esp32s3.elf", "gbc.esp32s3.elf", "nes.esp32s3.elf",
                                   "sms.esp32s3.elf"])
    man = rs.manifest("esp32s3")
    assert man["id"] != "local.retro" and man["title"] != retro_bench.TITLE
    assert sorted(man["moybyte"]["modules"]) == ["gbc", "nes", "pce", "sms"]
    dst = tmp_path / "out"
    assert rs.cart("esp32s3", "stats", man, str(dst)) == ["pce"]
    assert sorted(os.listdir(dst)) == sorted(
        ["LICENSES.txt", "SOURCE.txt", "main.wasm", "manifest.json", "main.esp32s3.elf",
         "gbc.esp32s3.elf", "nes.esp32s3.elf", "sms.esp32s3.elf"])


class _Console:
    """A board as Board.play drives it: the game's log grows by one line each
    `line` seconds of the clock, which `drain` moves on."""

    def __init__(self, clock, fail=None, line=5):
        self.clock, self.fail, self.cart, self.held = clock, fail, None, []
        self.line, self.at = line, []
        self.opened = self.asked = 0

    def state(self):
        return {"cart": self.cart}

    def leave_cart(self):
        self.cart = None

    def drain(self, s):
        self.clock[0] += s

    def pyexec(self, src, **_kw):
        self.held.append(src)
        self.at.append(self.clock[0] - self.opened)

    def pyval(self, src, **_kw):
        if "files_root" in src:
            return "/sd/files"
        if "folder_of" in src:
            return "/sd/apps/retro_speed"
        if "_speed_fresh" in src:
            assert self.cart is None and "/sd/apps/retro_speed" in src
            return 1
        if "_give(" in src:
            self.cart, self.opened = "RetroSpeed", self.clock[0]
            return True
        if "_speed_log" in src:
            seen = int(src.split("(")[1].rstrip(")"))
            n = int((self.clock[0] - self.opened) / self.line) if self.opened and self.line else 0
            return n, ["gbc: 300 frames, 100 drawn in %d ms" % (self.line * 1000)] * (n - seen), ["[x]"]
        if "_speed_read" in src:
            t = int(self.clock[0] * 1000)
            return [((t, t // 2, t // 100, 0, 1, 0), t, 3), (1 << 18, 1 << 17, 15 << 20, 14 << 20)]
        if ".load()" in src:
            return (0, 0, 0, 0, 0, 2, 0)
        if ".mem()" in src:
            return (1, 1, 19 << 20, 15 << 20)
        if "cart_error" in src:
            return self.fail
        raise AssertionError(src)


@pytest.fixture
def board(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(rs.time, "monotonic", lambda: clock[0])

    def make(fail=None, line=5):
        d = os.path.join(ROOT, "firmware", "guition_jc3248w535")
        return rs.Board(_Console(clock, fail, line), "guition_s3", d)
    return make


GAME = {"rom": "/x/a.gbc", "kind": "a city builder", "press": [], "hold": ["right"], "from": 0,
        "apart": False}
ITEM = "Roms/RetroSpeed/speed.gbc"


def test_a_play_is_two_windows_with_nothing_held_after(board):
    bd = board()
    rec = bd.play("gbc", GAME, ITEM, 2, 40.0)
    assert "error" not in rec, rec
    assert rec["where"] == "flash" and len(rec["runs"]) == 2
    for r in rec["runs"]:
        assert (r["emulated"], r["drawn"]) == (60.0, 20.0) and r["secs"] >= 40.0
        assert r["sound_short"] == pytest.approx(1.0, abs=0.02) and r["underruns"] == 0
    assert bd.b.cart is None and "False" in bd.b.held[-1]


@pytest.mark.parametrize("line", [5, 10])
def test_presses_and_play_come_by_the_games_own_seconds(board, line):
    """At half speed (a line of 300 frames in ten seconds) each comes at twice
    the time, so on the same pictures."""
    bd = board(line=line)
    game = dict(GAME, press=[[12, "run"], [30, "a"]], hold=["b"])
    game["from"] = 60
    assert "error" not in bd.play("gbc", game, ITEM, 1, 40.0)
    down = [at for at, src in zip(bd.b.at, bd.b.held) if "True" in src]
    slow = line / 5.0
    assert len(down) == 3
    assert down[0] == pytest.approx(12 * slow, abs=1.5) and down[1] == pytest.approx(30 * slow, abs=1.5)


def test_a_game_played_apart_is_opened_for_each_window(board):
    bd = board()
    rec = bd.play("gbc", dict(GAME, press=[[12, "run"]], apart=True), ITEM, 2, 40.0)
    assert "error" not in rec and len(rec["runs"]) == 2
    assert sum("'run', True" in src for src in bd.b.held) == 2


def test_a_game_that_does_not_run_is_given_up_on(board):
    bd = board(line=0)
    rec = bd.play("gbc", dict(GAME, press=[[12, "run"]]), ITEM, 1, 40.0)
    assert rec["error"].startswith("it played 5 s of its own in ") and bd.b.cart is None


def test_the_boards_own_copy_of_a_game_is_found_and_saves_go(tmp_path):
    env = {"_gated": lambda fn: fn()}
    exec(rs._HELPER, env)
    (tmp_path / "Roms" / "gba").mkdir(parents=True)
    (tmp_path / "Roms" / "gba" / "A Game.gba").write_bytes(b"x" * 9)
    top = str(tmp_path / "Roms")
    assert env["_speed_find"](top, "A Game.gba", 9) == top + "/gba/A Game.gba"
    assert env["_speed_find"](top, "A Game.gba", 8) is None         # another file of its name
    assert env["_speed_find"](top + "/none", "A Game.gba", 9) is None
    (tmp_path / "saves%2fa.sav").write_bytes(b"x")
    shutil.rmtree(top)
    assert env["_speed_fresh"](str(tmp_path)) == 1 and env["_speed_fresh"](str(tmp_path)) == 0


def test_the_log_is_read_to_its_end_in_plain_text():
    """Over the console's own log, whose read gives the entry asked for too."""
    import moy_log
    env = {}
    exec(rs._HELPER, env)
    moy_log.write(3, None, "before")
    seen, _ours, _last = env["_speed_log"](0)
    assert seen == moy_log.next() and env["_speed_log"](seen) == (seen, [], [])
    for i in range(40):
        moy_log.write(3, None, "\x1b[34m[debug] %d" % i)
    moy_log.write(3, None, "gbc: 300 frames, 0 drawn in 5000 ms")
    end, ours, last = env["_speed_log"](seen)
    assert end == seen + 41 and ours == ["gbc: 300 frames, 0 drawn in 5000 ms"]
    assert len(last) == 6 and last[-1] == " [34m[debug] 39"
    assert env["_speed_log"](end) == (end, [], [])


def test_a_line_that_is_no_text_is_passed_over(monkeypatch):
    """A board's read raises for a game's own bytes in an entry."""
    def read(seq, n):
        if seq == 3:
            raise UnicodeError
        return [(seq, 0, 3, 3, "gbc: %d frames, 1 drawn in 1 ms" % seq)] if seq < 6 else []
    monkeypatch.setitem(sys.modules, "moy_log", type("L", (), {
        "read": staticmethod(read), "next": staticmethod(lambda: 6)}))
    env = {}
    exec(rs._HELPER, env)
    seen, ours, _last = env["_speed_log"](1)
    assert seen == 6 and [t.split()[1] for t in ours] == ["1", "2", "4", "5"]


def test_missing_sound_is_of_the_frames_written():
    """`starved` is in output frames and `played` in the game's own, so the
    two do not add up (a 22,050 Hz game measured on a 44,100 Hz output,
    2026-12-23). A silent game is all missing, not a board with no output."""
    def read(played, starved, written):
        return [((0, played, starved, 0, 1, 0), written, 0), (1, 1, 1, 1)]
    short = lambda a, z: rs.Board.window(None, a, z, 40)["sound_short"]  # noqa: E731
    assert short(read(0, 0, 0), read(102581, 235156, 440320)) == 53.41
    assert short(read(5, 100, 0), read(5, 9100, 9000)) == 100.0
    assert short(read(5, 0, 7), read(5, 0, 7)) is None
    assert short([(None, 0, 0), (1, 1, 1, 1)], [(None, 9, 0), (1, 1, 1, 1)]) is None
    assert short([None, (1, 1, 1, 1)], [None, (1, 1, 1, 1)]) is None


def test_a_game_that_stopped_is_said_and_left(board):
    bd = board("RuntimeError: stuck")
    rec = bd.play("gbc", GAME, ITEM, 2, 40.0)
    assert rec["error"] == "RuntimeError: stuck" and bd.b.cart is None
    assert "failed: RuntimeError: stuck" in rs.row(rec)


def test_the_table_sets_flash_beside_psram(tmp_path):
    def rec(where, drawn, **more):
        r = {"emulated": 60.0, "drawn": drawn, "sound_short": None, "underruns": None,
             "psram_free": 15 << 20, "psram_block": 14 << 20}
        return dict({"board": "p4", "system": "nes", "game": "g", "where": where,
                     "runs": [r, dict(r, drawn=drawn + 1)]}, **more)
    f = tmp_path / "p4.json"
    f.write_text(json.dumps([rec("flash", 45.5), rec("PSRAM (in place)", 49.5)]))
    text = rs.table([str(f)]).splitlines()
    assert len(text) == 6 and text[0].count("|") == text[2].count("|") == len(rs.HEAD) + 1
    assert "| flash | 60.0 | 45.5 / 46.5 | - | - | 15.0 MB | 14.0 MB |" in text[2]
    assert text[5] == "- p4 nes: 46.0 drawn/s from flash, 50.0 from PSRAM (-8.0 %)"
