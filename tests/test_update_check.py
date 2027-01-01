"""`tools/board.py update-check` with no board attached: what is written by the
cable, the yes twice, what counts as a failure, and what is given back.

The console is a fake whose lines run as Python against stand-ins of the names
the check reaches (`Console`); its update window walks the real one's phases
(runtime/system/update_ui.py), its restarts are a board's own lines."""

import builtins
import hashlib
import json
import os
import struct
import sys
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import board                                                # noqa: E402
import board_flash                                          # noqa: E402
import p4_autotest as pa                                    # noqa: E402
import update_check as U                                    # noqa: E402

NAME = "guition_s3"
DIRS = board.boards()
APP, INSTALLER = b"\xe9app" * 5000, b"\xe9ins" * 3000


def table(app_size=0x800000):
    rows = [("nvs", 1, 2, 0x9000, 0x14000), ("otadata", 1, 0, 0x1D000, 0x2000),
            ("factory", 0, 0, 0x20000, 0x140000), ("ota_0", 0, 0x10, 0x160000, app_size),
            ("vfs", 1, 0x81, 0x160000 + app_size, 0x100000)]
    out = b"".join(struct.pack("<2sBBII16sI", b"\xaa\x50", t, s, off, size, n.encode(), 0)
                   for n, t, s, off, size in rows)
    return out.ljust(board_flash.PT_SIZE, b"\xff")


def install(app=APP):
    image = bytearray(b"\xff" * (0x160000 + len(app)))
    image[:4] = b"boot"
    image[0x8000:0x8000 + board_flash.PT_SIZE] = table()
    image[0x20000:0x20000 + len(INSTALLER)] = INSTALLER
    image[0x160000:] = app
    return bytes(image)


def manifest(label, version, app=APP):
    return {"filename": NAME + "-moybyte_guition_s3_app.bin", "label": label, "version": version,
            "size": len(app), "sha256": hashlib.sha256(app).hexdigest(),
            "installer": {"size": len(INSTALLER), "sha256": hashlib.sha256(INSTALLER).hexdigest()}}


STABLE, BETA = manifest("0.26", 29), manifest("beta 2026-12-28 07:40", 1798443648)
RESET = "rst:0xc (RTC_SW_CPU_RST),boot:0x28 (SPI_FAST_FLASH_BOOT)"


class Clock:
    now = 1000.0

    def time(self):
        return self.now

    monotonic = time

    def sleep(self, s):
        self.now += s


class Console:
    """The board: its store outlives its image, its image the check's writes."""

    def __init__(self, clock):
        self.clock = clock
        self.label, self.version, self.nkeys = "dev abc", 7, 3      # as found, a bench image
        self.settings = {"volume": 0, "theme": "night", U.CHANNEL: "stable"}
        self.carts = ["a.moy", "web.moy", "mine.moy"]
        self.networks, self.store, self.radio, self.cart = ["net"], (2, 1), None, None
        self.due = []                      # (when, line, what then happens)
        self.presses, self.wrote, self.opened = 0, [], 0
        self.phase, self.stall, self.deaf = None, False, 0
        self.boot = [(1.0, RESET), (60.0, "MOYINST installed"), (0.5, RESET),
                     (6.0, "Moybyte OTA: marked app valid (slot ota_0)")]
        self.arrives = lambda: None        # what else the new version does
        self.full = True
        self.verdict, self.error, self.unsaved = False, None, {}

    # -- the names a line reaches

    def window(self):
        self.opened += 1
        self.phase = "updated" if self.verdict else "checking"
        self.verdict = False
        self.at = self.clock.now

    def tick(self):
        if self.phase == "checking" and self.clock.now - self.at > 3:
            self.phase = "confirm_online"
        elif self.phase == "downloading" and not self.stall and self.clock.now - self.at > 40:
            self.phase = "confirm"
        while self.due and self.due[0][0] <= self.clock.now:
            _t, line, then = self.due.pop(0)
            if then:
                then()
            self.log(line)

    def button(self, _name, held):
        if not held:
            return
        self.presses += 1
        if self.deaf:
            self.deaf -= 1
        elif self.phase == "confirm_online":
            self.phase, self.at = "downloading", self.clock.now
        elif self.phase == "confirm":
            self.phase = "done"
            t = self.clock.now
            for i, (dt, line) in enumerate(self.boot):
                t += dt
                self.due.append((t, line, self.updated if i == len(self.boot) - 1 else None))

    def updated(self):
        self.label, self.version, self.nkeys, self.phase = BETA["label"], BETA["version"], 2, None
        self.arrives()

    def env(self):
        c = self
        mods = {"moy_docs": types.SimpleNamespace(load_system=lambda r: dict(c.settings),
                                                  load_wifi=lambda r: c.networks),
                "moy_seed": types.SimpleNamespace(load_store_version=lambda r: c.store),
                "moy_net": types.SimpleNamespace(ota_keys=lambda: ("k",) * c.nkeys),
                "moy_ota": types.SimpleNamespace(FIRMWARE_VERSION=c.version),
                "moy_c6": types.SimpleNamespace(shim_version=lambda: c.radio)}
        channel = lambda: c.settings.get(U.CHANNEL) or "stable"           # noqa: E731
        ws = types.SimpleNamespace(
            wm=types.SimpleNamespace(windows={"desktop": types.SimpleNamespace(full=lambda: c.full)},
                                     focus_key="desktop",
                                     full_key=lambda: setattr(c, "full", not c.full)),
            carts_root="/moy/carts", with_sd=lambda fn: fn(), _g=self.g,
            prefs=types.SimpleNamespace(write_now=lambda: None),
            carts=types.SimpleNamespace(all=[{"path": "/moy/carts/" + n} for n in c.carts]),
            system=types.SimpleNamespace(flush=c.flush, set=c.settings.__setitem__, delete=c.settings.__delitem__),
            toggles=types.SimpleNamespace(
                ota_channel=channel,
                cycle_channel=lambda d: c.settings.__setitem__(
                    U.CHANNEL, "stable" if channel() == "unstable" else "unstable")),
            updater=types.SimpleNamespace(version_label=lambda: c.label, error=None, dl_done=5),
            update_ui=types.SimpleNamespace(_upd_phase=c.phase, _upd_msg="", offered=BETA["label"],
                                            open_update_online=c.window),
            input=types.SimpleNamespace(source=lambda n: types.SimpleNamespace(set_button=c.button)))
        real = builtins.__import__
        return {"ws": ws, "__builtins__": dict(vars(builtins), __import__=lambda n, *a: mods.get(n) or real(n, *a))}

    # -- the driver's face (p4_autotest.P4Board)

    attach_only = True

    def __call__(self, port, board_dir=None, log=None):
        self.log, self.g = log or (lambda s: None), {}
        return self

    def drain(self, secs):
        self.clock.now += secs
        self.tick()
        return []

    def pyval(self, expr, timeout=0, strict=False):
        self.clock.now += 0.05
        self.tick()
        got = eval(expr, self.env())                                 # noqa: S307
        self.log("PY %r" % (got,))
        return got

    def pyexec(self, code, timeout=0, strict=False):
        self.tick()
        env = self.env()
        exec(code, env)                                              # noqa: S102
        self.g.update({k: v for k, v in env.items() if k.startswith("_update")})
        return True

    def state(self, timeout=8.0, keys=None):
        return {"stack": ["launcher"], "cart": self.cart, "cart_error": self.error}

    def flush(self):
        self.settings.update(self.unsaved)

    def leave_cart(self):
        if self.cart:
            self.unsaved = {"plays": 1}
        self.cart, self.full = None, False

    def cmd(self, text, wait_for=None, timeout=8.0):
        assert text.startswith("run ")
        self.cart = text[4:]

    def close(self):
        pass


@pytest.fixture
def far(monkeypatch, tmp_path):
    clock = Clock()
    c = Console(clock)
    c.table, c.image, c.reset = table(), install(), 0
    monkeypatch.setattr(U.Link.__init__, "__defaults__", (print, clock))
    monkeypatch.setattr(board, "P4Board", c)
    monkeypatch.setattr(board, "resolve", lambda n, d: ("/dev/fake", "learned serial"))
    monkeypatch.setattr(board, "refuse_if_held", lambda p: None)
    monkeypatch.setattr(U, "store_format", lambda label: 2)
    monkeypatch.setenv("MOYBYTE_TIMINGS", str(tmp_path / "timings.csv"))

    class Release:
        def __init__(self, tag):
            self.m = {U.STABLE: STABLE, U.BETA: BETA}[tag]

        def read(self, name):
            assert name == "latest-%s.json" % NAME
            return json.dumps(self.m).encode()

        def download(self, name, path):
            assert name == NAME + "-moybyte_guition_s3_install.bin"
            with open(path, "wb") as f:
                f.write(c.image)
            return True
    monkeypatch.setattr(U.release_store, "Release", Release)
    monkeypatch.setattr(U.published, "__defaults__", (Release,))
    monkeypatch.setattr(board_flash, "read_table", lambda *a: (0, c.table))

    def esptool(chip, port, baud, *args, stub=None):
        if "write_flash" in args:
            rest = args[args.index("write_flash") + 1:]
            for off, path in zip(rest[::2], rest[1::2]):
                with open(path, "rb") as f:
                    c.wrote.append((int(off, 16), f.read()))
            c.label, c.version, c.nkeys = "0.26", 29, 2
        else:
            c.wrote.append(args[args.index("erase_region"):])
        return 0
    monkeypatch.setattr(board_flash, "_esptool", esptool)
    monkeypatch.setattr(board, "first_desk", lambda *a: None)
    monkeypatch.setattr(board, "wait_for_desk", lambda *a, **k: None)
    monkeypatch.setattr(board, "esptool_reset", lambda *a: setattr(c, "reset", c.reset + 1))
    c.out = tmp_path / "rec.json"
    c.run = lambda: (U.one(NAME, DIRS, str(c.out)), json.loads(c.out.read_text()))
    return c


def test_the_release_takes_the_beta_and_the_console_is_as_found(far, capsys):
    before = dict(far.settings)
    code, rec = far.run()
    assert code == 0, rec
    # the cable: otadata first, then the three parts, nothing of NVS or the store
    assert far.wrote[0] == ("erase_region", "0x1d000", "0x2000")
    assert [(off, len(d)) for off, d in far.wrote[1:]] == [
        (0, 0x9000), (0x20000, len(INSTALLER)), (0x160000, len(APP))]
    assert far.presses == 2 and far.settings == before
    assert (rec["found"], rec["bench"], rec["ends"]) == ("dev abc", True, BETA["label"])
    assert rec["restarts"] == 2 and not rec["watchdog"] and rec["steps"]["install"] > 60
    log = capsys.readouterr().out
    said = U.line(rec)
    assert said.startswith(NAME) and " ok " in said and "marked app valid" in said and "a bench image" in said
    assert "update window: confirm " in log and "night" not in log + far.out.read_text()      # a setting's value stays here


def test_a_yes_the_window_missed_is_said_again_and_an_old_verdict_passed(far):
    far.deaf, far.verdict = 1, True
    assert far.run()[0] == 0
    assert far.presses == 3 and far.opened == 2


@pytest.mark.parametrize("change, why", [
    (lambda c: setattr(c, "table", table(0x880000)), "another partition table"),
    (lambda c: setattr(c, "store", (3, 1)), "store is in format 3"),
    (lambda c: setattr(c, "networks", []), "knows no network"),
    (lambda c: setattr(c, "image", install(APP[:-1] + b"!")), "published app is not the one"),
])
def test_a_board_it_would_harm_is_refused_with_nothing_written(far, change, why):
    change(far)
    code, rec = far.run()
    assert code == 2 and rec["result"] == "not run" and why in rec["why"]
    assert far.wrote == [] and far.settings[U.CHANNEL] == "stable"


def test_a_board_held_in_its_loader_is_started_again(far):
    far.table, far.cart = table(0x880000), "Moy Home"
    far.run()
    assert far.reset == 1 and far.cart == "Moy Home"


def test_the_cart_that_stood_open_ends_before_the_cable_and_starts_again(far, monkeypatch):
    far.cart = "Moy Home"
    monkeypatch.setattr(board, "first_desk", lambda *a: far.__setattr__("ended", far.cart is None))
    far.arrives = lambda: setattr(far, "error", "error[K03] main.lua:779")
    code, rec = far.run()
    assert code == 0 and far.ended and far.full and far.cart == "Moy Home"
    assert far.settings["plays"] == 1 and U.line(rec).splitlines()[1].split(None, 2) == [
        "Moy", "Home", "ran before and no longer starts: error[K03] main.lua:779"]


def test_without_its_port_nothing_starts(far, monkeypatch):
    def gone(n, d):
        raise board.BoardError("no port looks like %s -- is it plugged in?\nmore" % n)
    monkeypatch.setattr(board, "resolve", gone)
    code, rec = far.run()
    assert code == 2 and "is it plugged in" in rec["why"]


def test_a_watchdog_on_the_way_fails_an_update_that_arrived(far):
    far.boot[2:2] = [(0.5, "rst:0x8 (TG1WDT_SYS_RST),boot:0x28"), (3.0, "MOYINST boot")]
    code, rec = far.run()
    assert code == 1 and rec["ends"] == BETA["label"]
    assert rec["bad"] == ["1 watchdog restart: TG1WDT_SYS_RST"]


def test_a_restart_during_the_download_fails_and_the_channel_goes_back(far):
    far.due.append((far.clock.now + 30, "rst:0x8 (TG1WDT_SYS_RST),boot:0x28", None))
    code, rec = far.run()
    assert code == 1 and "restarted while its update window was at 'downloading'" in rec["bad"][0]
    assert far.settings[U.CHANNEL] == "stable"


def test_a_download_that_stands_still_fails(far):
    far.stall = True
    assert "stands still at 'downloading'" in far.run()[1]["bad"][0]


def test_an_install_nobody_confirms_fails(far):
    far.boot = far.boot[:2]
    code, rec = far.run()
    assert code == 1 and "was not confirmed" in rec["bad"][0]


def test_a_lost_cart_a_moved_setting_and_a_new_radio_are_named(far, monkeypatch):
    def arrives():
        far.carts = ["a.moy", "web.moy", "fresh.moy"]
        far.settings["theme"] = "day"
        far.settings["new_row"] = 1
        far.radio = 6
    far.arrives, far.radio = arrives, 5
    monkeypatch.setattr(U.board_caps, "caps", lambda d: {"c6"})
    code, rec = far.run()
    assert code == 1 and rec["carts_new"] == ["fresh.moy"]
    assert rec["bad"] == ["1 cart gone: mine.moy", "settings moved: new_row, theme",
                          "the radio chip went from version 5 to 6"]
    assert far.settings == {"volume": 0, "theme": "night", U.CHANNEL: "stable"}


def test_a_built_in_the_new_firmware_retires_is_not_lost(far):
    far.carts = far.carts + ["moybyte.appearance.moy"]
    far.arrives = lambda: far.carts.remove("moybyte.appearance.moy")
    assert "moybyte.appearance.moy" in U.retired()
    assert far.run()[0] == 0


def test_a_channel_never_chosen_is_unset_again(far):
    del far.settings[U.CHANNEL]
    assert far.run()[0] == 0
    assert U.CHANNEL not in far.settings


def test_restarts_are_counted_by_their_cause():
    got = U.restarts([RESET, "Guru Meditation Error: Core 1 panic'ed (Interrupt wdt timeout on CPU1).",
                      RESET, "abort() was called at PC 0x1", RESET,
                      "E (1) task_wdt: Task watchdog got triggered. The following"])
    assert got["restarts"] == 3 and len(got["watchdog"]) == 2 and len(got["crash"]) == 1


def test_a_line_a_board_and_the_worst_exit(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("MOYBYTE_TIMINGS", str(tmp_path / "timings.csv"))
    ends = {"tdeck": {"result": "not run", "why": "no port"}, "p4": None,
            "cores3": {"result": "failed", "bad": ["it stopped"], "written": True, "found": "0.27"}}

    def run(cmd, log):
        name, out = cmd[3], cmd[5]
        if ends[name]:
            with open(out, "w") as f:
                json.dump(dict(ends[name], board=name, steps={"total": 1.0}), f)
    assert U.main(["tdeck", "cores3", "p4", "--logs", str(tmp_path)], run=run, dirs=DIRS) == 1
    said = sorted(ln for ln in capsys.readouterr().out.splitlines() if not ln.startswith("update check"))
    assert [ln.split()[:2] for ln in said] == [["cores3", "FAILED"], ["p4", "FAILED"], ["tdeck", "not"]]
    assert U.main(["tdeck", "--logs", str(tmp_path)], run=run, dirs=DIRS) == 2
    assert U.main(["nosuch"], run=run, dirs=DIRS) == 2


def test_the_board_tool_and_the_deploy_name_it():
    import deploy_dev
    assert "update-check" in deploy_dev.QUESTION
    with pytest.raises(SystemExit) as e:
        board.main(["update-check", "-h"])
    assert e.value.code == 0
    assert pa.RESET_MARKS[0] in U.GONE
