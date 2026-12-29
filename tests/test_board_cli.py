"""`tools/board.py` with no board attached.

The console on the far side is `runtime/boot/dev_channel.py`'s real `DevChannel`
over a fake workstation, behind a fake serial port whose clock advances as the
driver reads it -- so the verbs, the replies and the `py` evaluation are the
channel's own, and a ten-second measurement takes no time. What this cannot
prove is the device half of a shot or a pmem read against real MicroPython
buffers; that is a board's to show (the list in the tool's commit).

Port resolution runs against a synthetic port table and the tree's real
board.toml files, so a board added to the tree is resolved here too.
"""

import argparse
import contextlib
import io
import json
import os
import sys
import types
import zlib
from array import array

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "device"))

import board                                                    # noqa: E402
import p4_autotest                                              # noqa: E402
from runtime.dev_channel import DevChannel                      # noqa: E402
from runtime.moy_loop import perf_format as format_perf          # noqa: E402

DIRS = board.boards()
TDECK = DIRS["tdeck"]
P4 = DIRS["p4"]


# -- the port table -----------------------------------------------------------

S3_USB = "303a:1001"
CH343 = "1a86:55d3"
ZERO_SERIAL = "02:00:00:00:00:01"
TABLE = [
    ("/dev/ttyACM0", S3_USB, ZERO_SERIAL),
    ("/dev/ttyACM1", S3_USB, "02:00:00:00:00:02"),
    ("/dev/ttyACM2", S3_USB, "02:00:00:00:00:03"),
    ("/dev/ttyACM3", S3_USB, "02:00:00:00:00:04"),
    ("/dev/ttyACM4", CH343, "0000000005"),
]
ZERO_KNOWN = {ZERO_SERIAL: "xiao_zero"}


def test_every_console_board_is_a_choice():
    assert {"p4", "tdeck", "guition_s3", "guition_p4", "xiao_zero"} <= set(DIRS)


def test_the_only_ch343_and_a_learned_serial_need_no_open():
    """Two boards are settled by data alone: the Waveshare P4 is the only
    board declaring its usb id, and the Zero's serial is in the learned map."""
    claimed = board.claim(TABLE, DIRS, known=ZERO_KNOWN)
    assert claimed["/dev/ttyACM4"][0] == "p4"
    assert claimed["/dev/ttyACM0"][0] == "xiao_zero"
    assert board.resolve("p4", DIRS, TABLE, known={})[0] == "/dev/ttyACM4"


def test_no_board_file_names_a_unit():
    """Which MAC is which board is a fact about one desk, kept in the learned
    map outside the tree (`ports --remember`), never in a board file."""
    import re
    mac = re.compile(r"([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}")
    for name, d in DIRS.items():
        with open(os.path.join(d, "board.toml")) as f:
            text = f.read()
        assert "serial_number" not in text and not mac.search(text), name


def test_a_shared_usb_id_is_never_guessed():
    """Three boards share 303a:1001 with no serial on file. A guess would
    open the wrong board with the right line state, so the answer is the
    candidates and how to settle them."""
    with pytest.raises(board.BoardError) as exc:
        board.resolve("tdeck", DIRS, TABLE, known=ZERO_KNOWN)
    msg = str(exc.value)
    for port in ("/dev/ttyACM1", "/dev/ttyACM2", "/dev/ttyACM3"):
        assert port in msg
    assert "/dev/ttyACM0" not in msg, "the Zero is claimed by its serial"
    assert "--port" in msg and "ports --probe" in msg


def test_a_learned_serial_settles_it_whatever_the_number():
    known = {"02:00:00:00:00:03": "tdeck", **ZERO_KNOWN}
    assert board.resolve("tdeck", DIRS, TABLE, known=known) == (
        "/dev/ttyACM2", "learned serial")
    moved = [(p.replace("ACM2", "ACM7"), u, s) for p, u, s in TABLE]
    assert board.resolve("tdeck", DIRS, moved, known=known)[0] == "/dev/ttyACM7"


def test_an_unplugged_board_says_so():
    table = [t for t in TABLE if t[1] != CH343]
    with pytest.raises(board.BoardError, match="plugged in"):
        board.resolve("p4", DIRS, table, known={})


def test_learning_round_trips(tmp_path, monkeypatch):
    path = tmp_path / "cfg" / "boards.json"
    monkeypatch.setenv("MOYBYTE_BOARDS_FILE", str(path))
    assert board.load_identities() == {}
    board.learn("02:00:00:00:00:03", "tdeck")
    board.learn("02:00:00:00:00:04", "guition_s3")
    board.learn(None, "p4")
    assert json.loads(path.read_text()) == {
        "02:00:00:00:00:03": "tdeck", "02:00:00:00:00:04": "guition_s3"}
    assert os.listdir(path.parent) == ["boards.json"], "no temp file left"


def test_remember_writes_without_opening_anything(tmp_path, monkeypatch):
    monkeypatch.setenv("MOYBYTE_BOARDS_FILE", str(tmp_path / "b.json"))
    monkeypatch.setattr(board, "port_table", lambda *a, **k: TABLE)
    monkeypatch.setattr(board, "holders", lambda port: [])

    def no_open(*a, **k):
        raise AssertionError("ports opened a port")

    monkeypatch.setattr(board, "P4Board", no_open)
    monkeypatch.setattr(p4_autotest, "P4Board", no_open)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert board.main(["ports", "--remember",
                           "02:00:00:00:00:04=guition_s3"]) == 0
    line = [ln for ln in out.getvalue().splitlines() if "ttyACM3" in ln][0]
    assert "guition_s3" in line and "learned serial" in line


def test_probe_asks_each_unclaimed_port_once(tmp_path, monkeypatch):
    """`ports --probe` opens only what no fact settles, and only where an
    open is side-effect free: an unheld 303a:1001 port no serial names. The
    CH343 and the Zero are claimed by data and never opened, a held port is
    somebody's session, and every answer is learned."""
    monkeypatch.setenv("MOYBYTE_BOARDS_FILE", str(tmp_path / "b.json"))
    board.learn(ZERO_SERIAL, "xiao_zero")
    answers = {"/dev/ttyACM1": "guition_p4", "/dev/ttyACM2": "tdeck"}
    asked = []
    monkeypatch.setattr(p4_autotest, "_probe_identity", lambda port, d, log: (
        asked.append(port) or answers.get(port)))
    monkeypatch.setattr(board, "holders", lambda port: (
        [(1, "pytest")] if port == "/dev/ttyACM3" else []))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        board._probe(TABLE, DIRS, board.load_identities())
    assert asked == ["/dev/ttyACM1", "/dev/ttyACM2"]
    assert board.load_identities() == {"02:00:00:00:00:02": "guition_p4",
                                       "02:00:00:00:00:03": "tdeck", **ZERO_KNOWN}


def test_usb_id_and_serial_come_from_sysfs(tmp_path):
    """The facts resolution runs on are read from the USB device node above
    the tty's interface -- no open, no udevadm."""
    dev = tmp_path / "devices" / "usb1" / "1-2"
    iface = dev / "1-2:1.0"
    iface.mkdir(parents=True)
    (dev / "idVendor").write_text("303A\n")
    (dev / "idProduct").write_text("1001\n")
    (dev / "serial").write_text("02:00:00:00:00:03\n")
    tty = tmp_path / "class" / "tty" / "ttyACM2"
    tty.mkdir(parents=True)
    os.symlink(str(iface), str(tty / "device"))
    sys_tty = str(tmp_path / "class" / "tty")
    assert p4_autotest.usb_id_of("/dev/ttyACM2", sys_tty) == "303a:1001"
    assert p4_autotest.usb_serial_of("/dev/ttyACM2", sys_tty) == (
        "02:00:00:00:00:03")
    assert p4_autotest.usb_id_of("/dev/ttyACM9", sys_tty) is None
    assert p4_autotest.usb_serial_of("/dev/ttyACM9", sys_tty) is None


def test_holders_names_the_process(tmp_path):
    proc = tmp_path / "proc"
    tty = tmp_path / "ttyACM2"
    tty.write_text("")
    (proc / "4242" / "fd").mkdir(parents=True)
    os.symlink(str(tty), str(proc / "4242" / "fd" / "5"))
    (proc / "4242" / "cmdline").write_bytes(b"python\0-m\0pytest\0suite.py\0")
    (proc / "77" / "fd").mkdir(parents=True)
    os.symlink("/dev/null", str(proc / "77" / "fd" / "0"))
    (proc / "self").mkdir()
    assert board.holders(str(tty), proc=str(proc)) == [
        (4242, "python -m pytest suite.py")]


def test_a_held_port_is_refused(monkeypatch):
    monkeypatch.setattr(board, "holders",
                        lambda port: [(99, "python -m pytest tests/x.py")])
    with pytest.raises(board.BoardError) as exc:
        board.refuse_if_held("/dev/ttyACM2")
    assert "pid 99" in str(exc.value) and "--force" in str(exc.value)


def test_the_driver_takes_the_port_exclusively():
    """The lock is what makes a second open fail instead of splitting the
    replies between two readers."""
    import inspect
    src = inspect.getsource(p4_autotest.P4Board.__init__)
    assert "self.ser.exclusive = True" in src
    assert src.index("exclusive") < src.index("self._open()")
    assert "self.ser.open()" in inspect.getsource(p4_autotest.P4Board._open)


# -- a console on the far end -------------------------------------------------


class Clock:
    """Stands in for `time` inside the driver: reading the port is what
    moves it, so drains of seconds cost nothing."""

    def __init__(self):
        self.now = 1000.0

    def time(self):
        return self.now

    def sleep(self, s):
        self.now += s


class Canvas:
    def __init__(self, w, h, stride=None, ox=0, oy=0, buf=None):
        self.w, self.h = w, h
        self._stride = stride or w
        self._bh = h
        self._ox, self._oy = ox, oy
        self._buf = buf if buf is not None else bytearray(
            2 * self._stride * (h + oy))


class Sched:
    rate, div, misses, steady, uncapped = 30, 1, 0, False, False


class Lua:
    """A Lua or compiled run: its cells are its C's."""

    def __init__(self, ws, cells):
        self.ws, self.cells = ws, cells

    def pmem_cells(self):
        return list(self.cells)


class Native:
    """A native run: its image is read into the console's Pmem."""

    def __init__(self, ws, cells):
        self.ws, self.cells = ws, cells
        self.flushed = 0

    def flush_pmem(self):
        self.flushed += 1
        for i, v in enumerate(self.cells):
            self.ws.run.project.pmem.cell(i, v)


class _Project:
    pmem = None

    def pmem_held(self):
        return self.pmem


class Player:
    def __init__(self):
        self.tick_ms = 0
        self.sched = Sched()
        self.notice = None
        self.lua = None


class WM:
    def __init__(self, windowed):
        self._stack = ["launcher", "desk"] if windowed else ["launcher"]
        self.windowed = windowed
        if windowed:
            self.windows, self.z_order, self.focus_key = {}, [], None
            self.desk = True

    def desk_open(self):
        return self.desk

    @property
    def stack(self):
        return types.SimpleNamespace(kinds=lambda: list(self._stack))


class WS:
    """The workstation surface the channel and the tool reach, behaving the
    way the real one does where the tool depends on it: `exit` from a cart on
    the windowed tier drops the desk with it (testing.md, 2026-09-22)."""

    def __init__(self, windowed=False, titles=("Brick Siege",)):
        self.wm = WM(windowed)
        self.cart = None
        self.cart_error = None
        self.diag_live = False
        self.show_fps = False
        self._uncap = False
        self.leases = types.SimpleNamespace(holders=lambda: [])
        self.wifi = None
        self._psave_ms = 300000
        self._psave_asleep = False
        self.frame_state = types.SimpleNamespace(frames_drawn=5, dirty=False)
        # the console's services, which this stand-in answers itself
        self.router = self.home = self.text = self.binding = self.perf = self
        self.toggles = self.saves = self.notices = self.intents = self.spine = self
        self.app_layers = ()
        self.carts = types.SimpleNamespace(
            all=[{"title": t} for t in titles])
        self.run = types.SimpleNamespace(player=Player(), canvas=Canvas(8, 4),
                                         cart_frame=None, view=None,
                                         project=_Project())
        self.homes = 0
        self.net_tps = None           # a lockstep rate, when a test sets one
        self.presses = []             # (source, button, held), as set
        self.input = types.SimpleNamespace(source=lambda name: types.SimpleNamespace(
            set_button=lambda button, held: self.presses.append((name, button, held))))

    def perf_net(self):
        return self.net_tps

    @property
    def screen(self):
        return self.wm._stack[-1]

    def set_diag_live(self, on, persist=True):
        self.diag_live = on

    def launch_named(self, name):
        for c in self.carts.all:
            if c["title"].lower() == name.lower():
                self.cart = dict(c)
                self.wm._stack.append("player")
                return c["title"]
        return None

    def mark_dirty(self):
        self.frame_state.dirty = True

    def exit(self):
        if self.cart:
            self.cart = None
            self.wm._stack = ["launcher"]
            if self.wm.windowed:
                self.wm.desk = False

    def go_home(self):
        self.homes += 1
        self.wm._stack = ["launcher"]
        if self.wm.windowed:
            self.wm.desk = False

    def open_desk(self):
        self.wm.desk = True
        self.wm._stack = ["launcher", "desk"]


class Pump:
    """The board's `pump`: `last`, its ticks_ms at the top of the current
    frame, which is where a dev command runs, and `drawn`, the frames drawn
    (here the console's own)."""

    def __init__(self, clock, ws):
        self.clock = clock
        self.ws = ws

    @property
    def last(self):
        return int(self.clock.now * 1000)

    @property
    def drawn(self):
        return self.ws.frame_state.frames_drawn


class Wire:
    """The serial port: lines written go to the real DevChannel, what it
    prints comes back, a running cart draws at the head of `fps` -- the rate
    moves on every 2 s -- and under PERF DIAG it emits a PERF line every 2 s
    naming the rate it drew at."""

    port = "/dev/fake"

    def __init__(self, ws, clock, fps=(58, 60, 57, 59, 60), comp=None):
        self.ws, self.clock = ws, clock
        self.ch = DevChannel(ws, types.SimpleNamespace(
            place=lambda x, y: None, down=False),
            env={"comp": comp, "pump": Pump(clock, ws)})
        self.to_host = b""
        self.pending = b""
        self.sent = []
        self.fps = list(fps)
        self.next_perf = clock.now + 2.0
        self._drawn = float(ws.frame_state.frames_drawn)

    def _tick(self, dt):
        """The console's frames over `dt` s: a cart draws at the head rate,
        the idle launcher draws nothing."""
        self.clock.now += dt
        if self.ws.cart and self.fps:
            self._drawn += self.fps[0] * dt
            self.ws.frame_state.frames_drawn = int(self._drawn)

    def write(self, data):
        self.pending += data
        while b"\n" in self.pending:
            line, self.pending = self.pending.split(b"\n", 1)
            text = line.decode()
            self.sent.append(text)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.ch.run(self.ws, text)
            self.to_host += out.getvalue().encode()
        return len(data)

    def flush(self):
        pass

    @property
    def in_waiting(self):
        return len(self.to_host)

    def read(self, n=1):
        if not self.to_host:
            self._tick(0.05)
            if self.clock.now >= self.next_perf:
                self.next_perf += 2.0
                cart = self.ws.cart["title"] if self.ws.cart else None
                fps = self.fps[0] if self.fps else 60
                if self.ws.cart and self.fps:
                    self.fps.append(self.fps.pop(0))
                if not self.ws.diag_live:      # the line is PERF DIAG's
                    return b""
                self.to_host += (format_perf({
                    "cart": cart, "fps": (fps, 60), "render": 9.0,
                    "logic": 3.0}) + "\n").encode()
            return b""
        d, self.to_host = self.to_host[:n], self.to_host[n:]
        return d

    def close(self):
        pass


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(p4_autotest, "time", c)
    monkeypatch.setattr(board, "time", c)
    return c


def console(clock, board_dir=TDECK, **kw):
    ws = WS(**{k: v for k, v in kw.items() if k in ("windowed", "titles")})
    wire = Wire(ws, clock, **{k: v for k, v in kw.items()
                              if k in ("fps", "comp")})
    return ws, wire, p4_autotest.P4Board(None, board_dir=board_dir, ser=wire)


def args(name="tdeck", **kw):
    return argparse.Namespace(board=name, **kw)


def run(fn, *a):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = fn(*a)
    return code, out.getvalue()


def test_state_prints_the_summary(clock):
    ws, wire, b = console(clock)
    code, out = run(board.cmd_state, b, args(json=False, keys=None))
    assert code == 0
    assert out.splitlines()[0].split() == ["stack", '["launcher"]']
    assert "cart" in out and "wifi_held" in out
    code, out = run(board.cmd_state, b, args(json=False, keys="screen"))
    assert out.strip() == 'screen      "launcher"'


def test_a_silent_board_names_the_way_back(clock):
    ws, wire, b = console(clock)
    wire.write = lambda data: len(data)          # a desktop that is not running
    with pytest.raises(board.BoardError) as exc:
        board.cmd_state(b, args(json=False, keys=None))
    assert "reboot" in str(exc.value) and "--soft" in str(exc.value)


def test_run_then_leave_puts_the_desk_back(clock):
    ws, wire, b = console(clock, board_dir=P4, windowed=True)
    code, out = run(board.cmd_run, b, args("p4", title="brick siege", settle=1.0))
    assert code == 0 and "running Brick Siege" in out
    assert ws.cart is not None
    code, out = run(board.cmd_leave, b, args("p4"))
    assert ws.cart is None
    assert ws.wm.desk is True and ws.wm._stack == ["launcher", "desk"]


def test_run_of_an_unknown_title_says_why(clock):
    ws, wire, b = console(clock)
    code, out = run(board.cmd_run, b, args(title="Nope", settle=1.0))
    assert code == 1 and "rescan" in out


def test_desk_comes_back_from_anywhere(clock):
    ws, wire, b = console(clock, board_dir=P4, windowed=True)
    ws.wm._stack = ["launcher", "settings"]
    ws.wm.desk = False
    code, out = run(board.cmd_desk, b, args("p4"))
    assert ws.homes == 1
    assert ws.wm._stack == ["launcher", "desk"] and ws.wm.desk is True


def test_perf_reports_the_median_and_restores_the_switches(clock):
    ws, wire, b = console(clock, fps=(50, 58, 60, 57, 59, 61))
    code, out = run(board.cmd_perf, b, args(titles=["Brick Siege"], secs=8.0,
                                            diag=False, uncap=True))
    assert code == 0, out
    assert "Brick Siege on tdeck:" in out
    assert "fps drawn (median of" in out
    assert ws.cart is None, "perf ends its cart"
    assert ws.uncap is False and ws.diag_live is False
    assert "uncap 1" in wire.sent and "uncap 0" in wire.sent
    # The shipping fps: PERF DIAG stays off, and the reading is the counter's.
    assert "diag 1" not in wire.sent and "(diag off" in out
    assert any(line.startswith("py (pump.last") for line in wire.sent)


def test_perf_keeps_a_switch_that_was_already_on(clock):
    ws, wire, b = console(clock)
    ws.uncap = True
    ws.diag_live = True
    ws.show_fps = True
    run(board.cmd_perf, b, args(titles=["Brick Siege"], secs=4.0, diag=True,
                                uncap=True))
    assert ws.uncap is True and ws.diag_live is True and ws.show_fps is True
    assert "uncap 0" not in wire.sent
    # measured with the FPS chip off, which `diag 1` turns on (#250)
    assert any("ws.show_fps = False" in line for line in wire.sent)


def test_perf_refuses_samples_that_name_another_cart(clock, monkeypatch):
    ws, wire, b = console(clock)
    real = ws.home.launch_named

    def wrong(name):
        got = real(name)
        ws.cart = {"title": "Other"}               # what PERF will name
        return got

    ws.home.launch_named = wrong
    code, out = run(board.cmd_perf, b, args(titles=["Brick Siege"], secs=4.0,
                                            diag=True, uncap=False))
    assert code == 1 and "PERF names cart=Other" in out


@pytest.mark.parametrize("rate", [30, 60])
def test_the_counter_reads_what_the_PERF_line_reads(clock, rate):
    """The shipping fps (PERF DIAG off, the drawn-frame counter) and --diag's
    (the PERF samples) are the same number off the same console -- a paced
    cart drawing 30 and an uncapped one drawing 60 -- so a new row compares
    with #66's."""
    import p4_perf
    got = {}
    for diag in (False, True):
        ws, wire, b = console(clock, fps=(rate,))
        ws.diag_live = diag
        got[diag] = p4_perf.measure(b, "Brick Siege", 8.0, lambda *x: None,
                                    diag=diag)
    assert abs(got[False]["fps"] - got[True]["fps"]) < 1.0, got
    assert abs(got[False]["fps"] - rate) < 1.0, got
    assert got[False]["n"] == 4 and got[False]["phases"]["render"] is None
    assert got[True]["phases"]["render"] == 9.0


def test_a_title_menu_is_pressed_past_before_the_measure(clock):
    """A roster cart that opens on a title menu is measured in play: the
    perf run presses A on its title and on its first row, as a player does,
    and a cart with no menu is pressed nothing."""
    import p4_perf
    ws, wire, b = console(clock, fps=(30,))
    p4_perf.measure(b, "Brick Siege", 4.0, lambda *x: None)
    assert ws.presses == [("perf", "a", True), ("perf", "a", False)] * 2
    ws, wire, b = console(clock, fps=(30,), titles=("Star Catcher",))
    p4_perf.measure(b, "Star Catcher", 4.0, lambda *x: None)
    assert ws.presses == []


def test_every_seed_cart_with_a_title_menu_is_pressed_past():
    """A seed cart that opens the lobby from its title has its start
    presses in p4_perf.TITLE_START, or a perf run would measure its menu."""
    import p4_perf
    from pathlib import Path
    menus = set()
    for folder in sorted(Path("system_carts").glob("*.moy")):
        src = "".join(p.read_text(encoding="utf-8")
                      for p in folder.glob("main.*"))
        if "moybyte.lobby()" in src:
            menus.add(json.loads((folder / "manifest.json").read_text())["title"])
    assert menus and menus == set(p4_perf.TITLE_START), menus


def test_the_counter_names_a_lockstep_match(clock):
    import p4_perf
    ws, wire, b = console(clock, fps=(30,))
    ws.net_tps = 30.0
    r = p4_perf.measure(b, "Brick Siege", 4.0, lambda *x: None)
    assert r["linked"] == 30.0


def test_the_counter_refuses_a_run_of_another_cart(clock):
    import p4_perf
    ws, wire, b = console(clock)
    real = ws.home.launch_named

    def wrong(name):
        got = real(name)
        ws.cart = {"title": "Other"}
        return got

    ws.home.launch_named = wrong
    with pytest.raises(RuntimeError, match="ran Other, not Brick Siege"):
        p4_perf.measure(b, "Brick Siege", 4.0, lambda *x: None)


def _perf_run(tmp_path, monkeypatch, uncap):
    """Coin Quest -- the paced seed cart, 30 by default -- on the REAL host
    console for 7 s of 60 Hz loop, under the kernel's loop and its PERF
    sampler (the trace tier's clock) with PERF DIAG on: each PERF line's
    drawn fps, beside the drawn-frame counter read the way tools/p4_perf.py
    reads it, at the same instants."""
    import p4_perf
    from runtime import moy_loop
    from runtime.perf_line import parse_perf
    from ws_helpers import build_ws, open_cart
    ws = build_ws(tmp_path)
    ws.uncap = uncap
    open_cart(ws, "Coin Quest")
    assert ws.cart_error is None, ws.cart_error
    ws.diag_live = True
    moy_loop.trace_init(60, True, 0)

    def frame(dt):
        ws.frame(1 / 60.0)
        if moy_loop.perf_due():
            ws.perf.perf_push(moy_loop)
        return ws.frame_state.frames_drawn

    moy_loop.register(ws.input.begin_frame, lambda: None, frame)
    moy_loop.capture(True)
    moy_loop.tick(ws.run.player.tick_ms)
    reads = []
    out = []
    for f in range(7 * 60):
        moy_loop.trace_clock(f * 1000 // 60)
        moy_loop.step()
        lines = [t[4:-1].replace("_", " ").replace("cart=Coin Quest", "cart=x")
                 .replace("fence ms", "fence_ms")
                 for t in moy_loop.trace_log().split() if t.startswith("say[PERF")]
        if lines:
            out += lines
            reads.append((f * 1000 // 60, moy_loop.drawn()))
    moy_loop.unregister()
    perf = [parse_perf(l)["fps"][0] for l in out]
    counter = [p4_perf.window_fps(a, b) for a, b in zip(reads, reads[1:])]
    return perf[1:], counter


@pytest.mark.parametrize("uncap, rate", [(False, 30), (True, 60)])
def test_the_counter_is_the_one_PERF_is_taken_from(tmp_path, monkeypatch,
                                                   uncap, rate):
    """On the real console, a paced cart and an uncapped one: the drawn-frame
    counter across a PERF window is that line's drawn fps, to the whole frame
    per second the line truncates to. A paced cart's tick-only frames are not
    drawn frames in either."""
    perf, counter = _perf_run(tmp_path, monkeypatch, uncap)
    assert len(counter) >= 2 and len(counter) == len(perf), (perf, counter)
    for p, c in zip(perf, counter):
        assert p <= c < p + 1, (perf, counter)
        assert abs(c - rate) <= 1.0, (perf, counter)


def test_pmem_reads_the_running_cart_s_cells(clock):
    ws, wire, b = console(clock)
    text = b"zone 1 failed\0"
    cells = [int.from_bytes(text[i:i + 4].ljust(4, b"\0"), "little")
             for i in range(0, len(text), 4)]
    ws.run.player.lua = Lua(ws, [7, -1] + [0] * 254)
    code, out = run(board.cmd_pmem, b, args(text=False, start=0))
    assert out.split()[:3] == ["0:", "7", "-1"]
    ws.run.player.lua = Lua(ws, cells + [0] * (256 - len(cells)))
    code, out = run(board.cmd_pmem, b, args(text=True, start=0))
    assert out.strip() == "zone 1 failed"


def test_pmem_flushes_a_native_run_into_the_console_s_pmem(clock):
    ws, wire, b = console(clock)
    from runtime.widgets import Pmem
    ws.run.project.pmem = Pmem()
    ws.run.player.lua = Native(ws, [5, 6] + [0] * 254)
    code, out = run(board.cmd_pmem, b, args(text=False, start=0))
    assert ws.run.player.lua.flushed == 1
    assert out.split()[:3] == ["0:", "5", "6"]


def test_pmem_with_no_cart_says_so(clock):
    ws, wire, b = console(clock)
    code, out = run(board.cmd_pmem, b, args(text=False, start=0))
    assert code == 1 and out.startswith("no pmem")


# -- the C6 radio's firmware ----------------------------------------------------


class C6Radio:
    """`ws.c6_updater` over a stream that fails a read past its end, as the
    boards' lwIP does after a plain-HTTP close."""

    def __init__(self, activates=True, verifies=True):
        self.updater = types.SimpleNamespace(error=None, begin_download=self._begin)
        self.error = None
        self.dl_done = 0
        self.size = None
        self.sink = None
        self.activates, self.verifies = activates, verifies

    def _begin(self, m, sink):
        self.size, self.sink = m["size"], sink

    def download_step(self):
        if self.dl_done >= self.size:
            self.updater.error = "read failed (errno 128)"
            return False
        self.dl_done = min(self.size, self.dl_done + 16384)
        return self.dl_done < self.size

    def download_finish(self):
        if not self.verifies:
            self.error = "sha256 mismatch"
            return None
        return "<c6>"

    def activate(self):
        if self.activates:
            return True
        self.error = board.C6_NO_ACTIVATE
        return False


def c6_console(clock, monkeypatch, radio):
    ws, wire, b = console(clock, board_dir=P4)
    ws.c6_updater = radio
    held = []
    ws.wifi = types.SimpleNamespace(status=lambda: (True, "net", "10.0.0.2"))
    ws.spine.wifi_hold = held.append
    ws.spine.wifi_release = held.remove
    monkeypatch.setitem(sys.modules, "device_wifi", types.SimpleNamespace(
        autoconnect_wifi=lambda w: True))
    monkeypatch.setitem(sys.modules, "moy_ota", types.SimpleNamespace(SINK_C6=2))
    return b, held


def test_a_c6_image_streams_to_its_size_and_no_further(clock, monkeypatch):
    radio = C6Radio()
    b, held = c6_console(clock, monkeypatch, radio)
    code, out = run(board.c6_stream, b, "http://h/c6.bin", 100000, "ab" * 32)
    assert code == "activated"
    assert (radio.dl_done, radio.sink, radio.updater.error) == (100000, 2, None)
    assert held == [], "the radio lease outlived the stream"


def test_a_slave_without_activate_has_swapped_by_itself(clock, monkeypatch):
    b, held = c6_console(clock, monkeypatch, C6Radio(activates=False))
    code, _ = run(board.c6_stream, b, "http://h/c6.bin", 5000, "ab" * 32)
    assert code == "swapped"


def test_an_image_that_does_not_verify_is_never_handed_over(clock, monkeypatch):
    radio = C6Radio(verifies=False)
    radio.activate = lambda: pytest.fail("activated an unverified image")
    b, held = c6_console(clock, monkeypatch, radio)
    with pytest.raises(board.BoardError) as exc:
        board.c6_stream(b, "http://h/c6.bin", 5000, "ab" * 32)
    assert "sha256 mismatch" in str(exc.value)
    assert held == []


# -- the shot -----------------------------------------------------------------


PAL565 = (0x0000, 0x194A)


@pytest.fixture
def device_modules(monkeypatch):
    """What the helper imports on a board: `device_canvas`'s two tables and
    MicroPython's streaming `deflate`, here over zlib (whose smallest window is
    512 bytes where the board's is 256 -- the stream is the same format)."""
    dc = types.ModuleType("device_canvas")
    dc.PAL565 = PAL565
    dc.PAL565_WIRE = tuple(((c << 8) | (c >> 8)) & 0xFFFF for c in PAL565)
    zl = types.ModuleType("deflate")
    zl.ZLIB = 1

    class DeflateIO:
        def __init__(self, stream, fmt, wbits):
            self.s = stream
            self.c = zlib.compressobj(9, zlib.DEFLATED, max(9, wbits))

        def write(self, data):
            self.s.write(self.c.compress(bytes(data)))

        def close(self):
            self.s.write(self.c.flush())

    zl.DeflateIO = DeflateIO
    monkeypatch.setitem(sys.modules, "device_canvas", dc)
    monkeypatch.setitem(sys.modules, "deflate", zl)
    return dc


def rgb(v):
    r, g, bl = (v >> 11) & 0x1F, (v >> 5) & 0x3F, v & 0x1F
    return ((r << 3) | (r >> 2), (g << 2) | (g >> 4), (bl << 3) | (bl >> 2))


def frame(w, h, little_endian):
    """A frame whose every pixel is distinct, as the board stores it."""
    px = array("H", [(i * 2654435761) & 0xFFFF for i in range(w * h)])
    raw = array("H", px)
    if little_endian != (sys.byteorder == "little"):
        raw.byteswap()
    return px, bytearray(raw.tobytes())


def decode_png(data):
    """(w, h, rows of RGB tuples) from a filter-0 RGB PNG."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat, w, h = 8, b"", 0, 0
    while pos < len(data):
        n = int.from_bytes(data[pos:pos + 4], "big")
        tag = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + n]
        if tag == b"IHDR":
            w, h = int.from_bytes(body[:4], "big"), int.from_bytes(body[4:8], "big")
        elif tag == b"IDAT":
            idat += body
        pos += 12 + n
    raw = zlib.decompress(idat)
    stride = 1 + 3 * w
    return w, h, [[tuple(raw[y * stride + 1 + 3 * x:y * stride + 4 + 3 * x])
                   for x in range(w)] for y in range(h)]


class BandedComp:
    """A ping-pong compositor after a flush: `_back` has moved on, so the
    buffer the panel last took is the one before it."""

    def __init__(self, w, h, shown):
        self._w, self._h = w, h
        self._fbs = [bytearray(2 * w * h), shown]
        self._back = 0

    def copy_last_into(self, buf, stride, x, y, w, h, lx, ly, marks):
        """The glass as the panel shows it (modmoy_glass_banded.c)."""
        assert marks, "a shot has the touch pad's outlines"
        for r in range(h):
            a, b = 2 * ((y + r) * self._w + x), 2 * ((ly + r) * stride + lx)
            buf[b:b + 2 * w] = self._fbs[self._back - 1][a:a + 2 * w]


@pytest.mark.parametrize("raw", [False, True])
def test_shot_of_the_screen_is_the_last_shown_buffer(clock, device_modules,
                                                     tmp_path, raw):
    w, h = 16, 12
    px, fb = frame(w, h, little_endian=False)      # an SPI panel's order
    comp = BandedComp(w, h, fb)
    ws, wire, b = console(clock, comp=comp)
    out = tmp_path / "s.png"
    code, text = run(board.cmd_shot, b, args(out=str(out), source="screen",
                                             raw=raw))
    assert code == 0, text
    gw, gh, rows = decode_png(out.read_bytes())
    assert (gw, gh) == (w, h)
    assert rows[0][0] == rgb(px[0]) and rows[h - 1][w - 1] == rgb(px[-1])
    assert all(rows[y][x] == rgb(px[y * w + x])
               for y in range(h) for x in range(w))
    assert ws._g["_shot"] is None, "the board lets go of the frame"


def test_shot_of_a_dsi_board_reads_little_endian(clock, device_modules, tmp_path):
    device_modules.PAL565_WIRE = PAL565
    w, h = 10, 6
    px, fb = frame(w, h, little_endian=True)
    comp = BandedComp(w, h, fb)
    comp._fbs = [bytearray(2 * w * h), bytearray(2 * w * h), fb]
    comp._back = 1
    comp._pend3 = [(0, "game")]                # queued, not yet on the glass
    ws, wire, b = console(clock, board_dir=P4, comp=comp)
    out = tmp_path / "p4.png"
    run(board.cmd_shot, b, args("p4", out=str(out), source="screen", raw=False))
    _w, _h, rows = decode_png(out.read_bytes())
    assert rows[2][3] == rgb(px[2 * w + 3])


def test_shot_of_the_game_canvas_crops_its_view(clock, device_modules, tmp_path):
    stride, bh = 20, 10
    px, buf = frame(stride, bh, little_endian=False)
    ws, wire, b = console(clock, comp=BandedComp(4, 4, bytearray(32)))
    ws.run.canvas = Canvas(6, 3, stride=stride, ox=4, oy=2, buf=buf)
    out = tmp_path / "g.png"
    run(board.cmd_shot, b, args(out=str(out), source="game", raw=False))
    w, h, rows = decode_png(out.read_bytes())
    assert (w, h) == (6, 3)
    assert rows[0][0] == rgb(px[2 * stride + 4])
    assert rows[2][5] == rgb(px[4 * stride + 9])


@pytest.mark.parametrize("angle", [90, 270])
def test_a_portrait_scan_buffer_turns_back_to_landscape(angle):
    """The inverse of the rotated compositor's rect rotation, pixel by pixel: rotate
    a landscape picture onto portrait glass the way the PPA does, and the
    shot's unrotate hands back the landscape."""
    from runtime.glass_binding import rotate_rect
    lw, lh = 7, 5
    land = array("H", range(1, lw * lh + 1))
    pw, ph = lh, lw
    portrait = array("H", bytes(2 * pw * ph))
    for y in range(lh):
        for x in range(lw):
            px_, py_, _w, _h = rotate_rect(x, y, 1, 1, angle, lw, lh)
            portrait[py_ * pw + px_] = land[y * lw + x]
    back, w, h = board.unrotate(portrait, pw, ph, angle)
    assert (w, h) == (lw, lh)
    assert back == land


def test_shot_of_a_rotated_compositor_is_landscape(clock, device_modules,
                                                   tmp_path):
    device_modules.PAL565_WIRE = PAL565
    pw, ph = 6, 9                                   # portrait glass
    px, fb = frame(pw, ph, little_endian=True)
    comp = types.SimpleNamespace(_fbs=[bytearray(2 * pw * ph), fb,
                                       bytearray(2 * pw * ph)],
                                 _front=1, _back=2, _pw=pw, _ph=ph,
                                 _w=ph, _h=pw, angle=90)
    ws, wire, b = console(clock, board_dir=DIRS["guition_p4"], comp=comp)
    out = tmp_path / "r.png"
    run(board.cmd_shot, b, args("guition_p4", out=str(out), source="screen",
                                raw=False))
    w, h, rows = decode_png(out.read_bytes())
    assert (w, h) == (ph, pw)
    # landscape (x, y) sits at portrait (y, lw - 1 - x) at 90 degrees
    assert rows[1][2] == rgb(px[(ph - 1 - 2) * pw + 1])


@pytest.mark.parametrize("angle", [0, 90, 270])
def test_a_part_of_the_screen_is_the_whole_one_s_pixels(clock, device_modules, angle):
    """`grab` with a `rect` of the landscape picture reads that part of the
    whole grab, on a banded board and on both ways a portrait scan buffer
    hangs, and sends its share of the bytes alone."""
    lw, lh = 40, 24
    pw, ph = (lh, lw) if angle else (lw, lh)
    _px, fb = frame(pw, ph, little_endian=False)
    comp = BandedComp(pw, ph, fb)
    if angle:
        comp._pw, comp._ph, comp.angle = pw, ph, angle
    _ws, wire, b = console(clock, comp=comp)
    whole, w, h = board.grab(b)
    assert (w, h) == (lw, lh)
    for x, y, rw, rh in ((0, 0, 5, 3), (11, 7, 13, 9), (lw - 6, lh - 4, 6, 4)):
        part, w, h = board.grab(b, rect=(x, y, rw, rh))
        assert (w, h) == (rw, rh)
        assert list(part) == [whole[r * lw + c] for r in range(y, y + rh)
                              for c in range(x, x + rw)]


def test_the_shot_helpers_are_one_py_upload_per_shot(clock, device_modules,
                                                     tmp_path):
    """Round trips are the cost on a board -- one per frame, 200 ms each --
    so the bands must be few: the helpers, the open, and one reply a band."""
    w, h = 64, 64
    _px, fb = frame(w, h, little_endian=False)
    ws, wire, b = console(clock, comp=BandedComp(w, h, fb))
    run(board.cmd_shot, b, args(out=str(tmp_path / "x.png"), source="screen",
                                raw=True))
    nexts = [s for s in wire.sent if s == "py ws._g['_shot_next']()"]
    assert len(nexts) == 1, "8 KB is one band"


# -- waiting for a board after a reset ------------------------------------------


class _Booting:
    """A board just reset, on a virtual clock: silent until `quiet`, its
    console up after that (the first line), the desk answering `state` from
    `desk` on. Records every open and the time of every `state` sent."""

    def __init__(self, clock, quiet, desk, repl=False):
        self.clock, self.quiet, self.desk, self.repl = clock, quiet, desk, repl
        self.opens = 0
        self.sent = []

    def __call__(self, port, board_dir=None, log=None):
        self.opens += 1
        self.lines = []
        self.log = log or (lambda s: None)
        return self

    def drain(self, secs):
        self.clock[0] += secs
        if self.clock[0] >= self.quiet and not self.lines:
            self.log("Moybyte T-Deck (mainline) boot")
            self.lines.append("Moybyte T-Deck (mainline) boot")
            return self.lines[:]
        return []

    def state(self, timeout=8.0):
        self.sent.append(self.clock[0])
        self.clock[0] += timeout
        if self.repl:
            self.lines += [">>> state", "NameError: name 'state' isn't defined"]
        elif self.clock[0] >= self.desk:
            return {"stack": ["launcher"]}
        raise RuntimeError("no STATE reply")

    def close(self):
        pass


def _virtual_time(monkeypatch, clock):
    def sleep(s):
        clock[0] += s
    monkeypatch.setattr(board, "time", types.SimpleNamespace(
        time=lambda: clock[0], sleep=sleep))


def test_a_board_just_reset_is_not_written_to_before_it_speaks(monkeypatch):
    """A line that reaches a USB-Serial/JTAG console before its boot reads
    stdin stalls the endpoint, and a reopen then lands 0x03 in the board's
    stdin -- Ctrl-C to the boot (tools/patch_usj_rx_init.py). So after a
    reset the waiter sends nothing until a line arrives. It still reopens
    the port between polls: a reset can replace the node under a handle held
    across it (the Guition S3's does), and an open alone is harmless."""
    clock = [0.0]
    _virtual_time(monkeypatch, clock)
    b = _Booting(clock, quiet=2.5, desk=15.0)
    monkeypatch.setattr(board, "P4Board", b)
    st = board.wait_for_desk("tdeck", DIRS, port="/dev/null", quiet=True,
                             reset=True)
    assert st == {"stack": ["launcher"]}
    assert b.opens > 1
    assert b.sent and min(b.sent) >= 2.5, b.sent


def test_a_silent_board_is_asked_once_the_quiet_has_run_out(monkeypatch):
    """A board whose boot is already over prints nothing in kid mode."""
    clock = [0.0]
    _virtual_time(monkeypatch, clock)
    b = _Booting(clock, quiet=1e9, desk=0.0)
    monkeypatch.setattr(board, "P4Board", b)
    assert board.wait_for_desk("tdeck", DIRS, port="/dev/null", quiet=True,
                               reset=True)
    assert b.sent[0] >= board.HEAR_S


def test_a_wait_with_no_reset_asks_at_once(monkeypatch):
    clock = [0.0]
    _virtual_time(monkeypatch, clock)
    b = _Booting(clock, quiet=1e9, desk=0.0)
    monkeypatch.setattr(board, "P4Board", b)
    assert board.wait_for_desk("tdeck", DIRS, port="/dev/null", quiet=True)
    assert b.sent[0] < 1.0


class _Floor(_Booting):
    """A board in the recovery floor, whose next start after a `retry` is
    good (`heals`) or the floor again."""

    def __init__(self, clock, heals):
        super().__init__(clock, quiet=0.0, desk=0.0)
        self.heals, self.told = heals, []
        self.ser = types.SimpleNamespace(write=self.told.append)

    def state(self, timeout=8.0):
        if self.told and self.heals:
            return {"stack": ["launcher"], "screen": "launcher"}
        return {"screen": "recovery", "recovery": "boot_loop", "crash": {"reset": "int_wdt"}}


def test_the_recovery_floor_is_no_desk(monkeypatch, capsys):
    """It answers `state`; a reboot that ends there has failed. A flash tells
    it to start again, once, and says so."""
    clock = [0.0]
    _virtual_time(monkeypatch, clock)
    b = _Floor(clock, heals=True)
    monkeypatch.setattr(board, "P4Board", b)
    with pytest.raises(board.OnTheFloor, match="boot_loop.*int_wdt"):
        board.wait_for_desk("tdeck", DIRS, port="/dev/null", quiet=True)
    assert not b.told
    st = board.wait_for_desk("tdeck", DIRS, port="/dev/null", quiet=True, retry=True)
    assert st["screen"] == "launcher" and b.told == [b"retry\n"]
    assert "sent `retry` once" in capsys.readouterr().out
    b = _Floor(clock, heals=False)
    monkeypatch.setattr(board, "P4Board", b)
    with pytest.raises(board.OnTheFloor):
        board.wait_for_desk("tdeck", DIRS, port="/dev/null", quiet=True, retry=True)
    assert b.told == [b"retry\n"]


def test_a_board_at_the_repl_is_named_as_one(monkeypatch):
    clock = [0.0]
    _virtual_time(monkeypatch, clock)
    b = _Booting(clock, quiet=0.0, desk=0.0, repl=True)
    monkeypatch.setattr(board, "P4Board", b)
    with pytest.raises(board.BoardError) as exc:
        board.wait_for_desk("tdeck", DIRS, port="/dev/null", timeout=30,
                            quiet=True, reset=True)
    assert "REPL" in str(exc.value) and "reboot --soft" in str(exc.value)


def _flash_waits(monkeypatch, booting):
    """cmd_flash over a board whose first desk wait runs out, `booting` or
    not: the resets it sent and the waits it made."""
    did = []
    waits = iter([board.NoDesk("no desk", booting), {"stack": ["launcher"]}])

    def wait(name, dirs, port=None, timeout=0, quiet=False, reset=False, retry=False,
             record=False):
        assert retry, "a flash starts a board that stands on the recovery floor"
        assert record, "a flash's log holds what the board said from the reset on"
        did.append(("wait", timeout, reset))
        got = next(waits)
        if isinstance(got, Exception):
            raise got
        return got
    monkeypatch.setattr(board, "wait_for_desk", wait)
    monkeypatch.setattr(board, "esptool_reset", lambda n, d, p: did.append(("reset",)))
    monkeypatch.setattr(board, "stable", lambda p: p)
    monkeypatch.setattr(board, "refuse_if_held", lambda p: None)
    monkeypatch.setattr(board.subprocess, "call", lambda *a, **k: 0)
    monkeypatch.setattr(board, "attach", lambda name, dirs, port=None, force=False: (
        did.append(("attach", port)) or types.SimpleNamespace(close=lambda: None)))
    a = argparse.Namespace(build=False, port="/dev/x", force=False, wipe_nvs=False,
                           timeout=120.0, image_of=None, new_table=False, main=False)
    assert board.cmd_flash("guition_p4", DIRS, a) == 0
    return did


def test_a_flashed_board_still_booting_is_never_reset(monkeypatch):
    """A reset during a new image's first boot marks it ABORTED and hands the
    console to its installer: a board that prints its boot is waited for."""
    assert _flash_waits(monkeypatch, booting=True) == [
        ("wait", 60.0, True), ("wait", 120.0, False), ("attach", "/dev/x")]


def test_a_flashed_board_silent_or_in_its_loader_is_reset_once(monkeypatch):
    assert _flash_waits(monkeypatch, booting=False) == [
        ("wait", 60.0, True), ("reset",), ("wait", 60.0, True), ("attach", "/dev/x")]


def test_a_first_flash_on_a_named_port_learns_the_board(tmp_path, monkeypatch):
    """A new board's first flash names its port; once its desk answers, the
    flash attaches on that port, which records what the board says it is
    against the port's USB serial, so later commands find it by itself."""
    monkeypatch.setenv("MOYBYTE_BOARDS_FILE", str(tmp_path / "b.json"))
    monkeypatch.setattr(board, "wait_for_desk", lambda *a, **k: {"stack": ["launcher"]})
    monkeypatch.setattr(board, "stable", lambda p: p)
    monkeypatch.setattr(board, "refuse_if_held", lambda p: None)
    monkeypatch.setattr(board.subprocess, "call", lambda *a, **k: 0)
    monkeypatch.setattr(board.pa, "usb_serial_of", lambda p: "02:00:00:00:00:09")

    class _Desk:
        def __init__(self, port, board_dir=None, log=None):
            pass

        def drain(self, secs):
            return []

        def identify(self):
            return "cores3"

        def close(self):
            pass
    monkeypatch.setattr(board, "P4Board", _Desk)
    a = argparse.Namespace(build=False, port="/dev/x", force=False, wipe_nvs=False,
                           timeout=120.0, image_of=None, new_table=False, main=False)
    assert board.cmd_flash("cores3", DIRS, a) == 0
    assert board.load_identities() == {"02:00:00:00:00:09": "cores3"}


@pytest.mark.parametrize("heard, booting", [
    (["ESP-ROM:esp32p4", "boot:0x20 (DOWNLOAD)", "waiting for download"], False),
    ([], False),
    (["MOYINST boot guition_p4 reason=1", "MOYINST progress copy 400"], True)])
def test_a_wait_that_runs_out_says_whether_the_board_is_booting(
        monkeypatch, heard, booting):
    clock = [0.0]
    _virtual_time(monkeypatch, clock)
    left = list(heard)

    class _Talks(_Booting):
        def drain(self, secs):
            self.clock[0] += secs
            got, left[:] = left[:1], left[1:]
            return got
    monkeypatch.setattr(board, "P4Board", _Talks(clock, quiet=0.0, desk=1e9))
    with pytest.raises(board.NoDesk) as exc:
        board.wait_for_desk("tdeck", DIRS, port="/dev/null", timeout=40,
                            quiet=True, reset=True)
    assert exc.value.booting is booting


@pytest.mark.parametrize("record", [False, True])
def test_a_wait_with_no_desk_prints_what_the_board_said(monkeypatch, capsys, record):
    """Without `record` at the end, with it as each line comes; a board that
    said nothing is named as one that did."""
    clock = [0.0]
    _virtual_time(monkeypatch, clock)
    b = _Booting(clock, quiet=2.5, desk=1e9)
    monkeypatch.setattr(board, "P4Board", b)
    with pytest.raises(board.NoDesk):
        board.wait_for_desk("tdeck", DIRS, port="/dev/null", timeout=20,
                            quiet=True, reset=True, record=record)
    out = capsys.readouterr().out
    assert "s| Moybyte T-Deck (mainline) boot" in out
    monkeypatch.setattr(board, "P4Board", _Booting(clock, quiet=1e9, desk=1e9))
    with pytest.raises(board.NoDesk):
        board.wait_for_desk("tdeck", DIRS, port="/dev/null", timeout=20,
                            quiet=True, reset=True)
    assert "tdeck sent nothing" in capsys.readouterr().out


def test_a_wait_that_finds_the_desk_prints_no_line_unless_it_records(monkeypatch, capsys):
    clock = [0.0]
    _virtual_time(monkeypatch, clock)
    monkeypatch.setattr(board, "P4Board", _Booting(clock, quiet=1.0, desk=5.0))
    assert board.wait_for_desk("tdeck", DIRS, port="/dev/null", quiet=True, reset=True)
    assert capsys.readouterr().out == ""


def test_the_port_is_closed_only_to_open_it_again(monkeypatch):
    """A board's lines are lost while nobody holds its port, so a poll's pause
    is spent reading."""
    clock = [0.0]
    _virtual_time(monkeypatch, clock)
    monkeypatch.setattr(board.time, "sleep", lambda s: pytest.fail("a pause with the port closed"))
    b = _Booting(clock, quiet=2.5, desk=15.0)
    monkeypatch.setattr(board, "P4Board", b)
    assert board.wait_for_desk("tdeck", DIRS, port="/dev/null", quiet=True, reset=True)


def test_a_closed_port_gives_up_the_line_it_was_in():
    """The last words of a board that hangs have no newline."""
    heard = []
    wire = types.SimpleNamespace(read=lambda n: b"KERNEL first li", in_waiting=15,
                                 close=lambda: None)
    b = p4_autotest.P4Board("/dev/null", log=heard.append, ser=wire)
    b._pump()
    assert heard == []
    b.close()
    assert heard == ["KERNEL first li"] == b.lines


class _DeafAfterRestart:
    """A USB-Serial/JTAG port that restarts at 100 s and whose reading ends as
    the app starts, at `start`: what is said after that is heard from the first
    open past it."""

    port = "/dev/fake"

    def __init__(self, clock, start):
        self.clock, self.start, self.opens = clock, start, 0
        self.wire = (b"rst:0xc (RTC_SW_CPU_RST)\r\nentry 0x403c88a8\r\n"
                     b"W (169) flash HPM: HPM mode is optional feature\r\n")

    @property
    def in_waiting(self):
        return len(self.wire)

    def read(self, n):
        got, self.wire = self.wire[:n], self.wire[n:]
        if not got:
            self.clock.now += 0.2
        return got

    def close(self):
        pass

    def open(self):
        self.opens += 1
        if self.start is not None and self.clock.now > self.start:
            self.start = None
            self.wire += b"Moybyte OTA: marked app valid (slot ota_0)\r\n"


@pytest.mark.parametrize("name,start,opens", (
    ("guition_s3", 101.3, 1), ("guition_s3", 103.0, 2), ("p4", 101.3, 0)))
def test_a_restart_that_ends_the_reading_is_heard_on(monkeypatch, name, start, opens):
    """An attach-only board's port is opened again until the console is heard,
    ESP-IDF's lines aside, and then no more; a UART's never."""
    clock = types.SimpleNamespace(now=100.0)
    monkeypatch.setattr(p4_autotest, "time", types.SimpleNamespace(time=lambda: clock.now))
    wire = _DeafAfterRestart(clock, start)
    b = p4_autotest.P4Board(None, board_dir=DIRS[name], ser=wire)
    b.drain(1.5)
    assert wire.opens == 0
    heard = b.wait_line("marked app valid", timeout=10.0)
    assert bool(heard) == bool(opens) and wire.opens == opens
    b.drain(20.0)
    assert wire.opens == opens
    if opens:
        assert (wire.dtr, wire.rts) == (True, True)


class _ZeroLog:
    """A Zero's serial after a reset: its boot lines, half a second apart."""

    def __init__(self, lines):
        self.lines, self.left, self.closed = [], list(lines), 0

    def __call__(self, port, board_dir=None, log=None):
        return self

    def drain(self, secs):
        got = self.left[:1]
        del self.left[:1]
        self.lines += got
        return got

    def close(self):
        self.closed += 1


@pytest.mark.parametrize("name", ["c3_zero", "xiao_zero"])
@pytest.mark.parametrize("last", [
    "ZERO serving http://192.168.1.2/  (mDNS moy.local)",
    "ZERO SETUP  join 'moybyte-zero-e55d' (open) and the form opens itself"])
def test_a_zero_reboots_through_esptool_and_waits_for_its_boot_line(
        monkeypatch, name, last):
    """A Zero has no dev channel: `reboot` resets it through esptool (its
    [flash] facts) and waits for the line its store host ends a boot with,
    never for a desk's `state`."""
    did = []
    log = _ZeroLog(["Moybyte Zero boot", "ZERO wifi: home 192.168.1.2", last,
                    "ZERO firmware 0.8"])
    monkeypatch.setattr(board, "P4Board", log)
    monkeypatch.setattr(board, "stable", lambda p: p)
    monkeypatch.setattr(board, "refuse_if_held", lambda p: None)
    monkeypatch.setattr(board, "esptool_reset", lambda n, d, p: did.append(("reset", n, p)))
    monkeypatch.setattr(board, "wait_for_desk", lambda *a, **k: pytest.fail("a desk wait"))
    a = argparse.Namespace(port="/dev/zero_port", force=False, soft=False, timeout=30)
    assert board.cmd_reboot(name, DIRS, a) == 0
    assert did == [("reset", name, "/dev/zero_port")]
    assert log.lines[-1] == last and log.closed == 1


def test_a_zero_that_never_ends_its_boot_names_its_last_line(monkeypatch):
    clock = [0.0]
    _virtual_time(monkeypatch, clock)
    log = _ZeroLog(["Moybyte Zero (C3) boot"])
    real = log.drain

    def drain(secs):
        clock[0] += secs
        return real(secs)
    log.drain = drain
    monkeypatch.setattr(board, "P4Board", log)
    with pytest.raises(board.BoardError) as exc:
        board.wait_for_zero("c3_zero", DIRS, "/dev/zero_port", timeout=5)
    assert "Moybyte Zero (C3) boot" in str(exc.value)


def test_sh_interrupt_sends_the_channels_line_not_a_raw_ctrl_c(clock):
    """Ctrl-C in `board.py sh` is the dev channel's `sh ^C` line: a raw 0x03
    reaches a board's MicroPython REPL instead of the shell."""
    ws, wire, b = console(clock)
    b._pump = lambda: (_ for _ in ()).throw(KeyboardInterrupt())
    b.wait_line = lambda needle, timeout=10.0: "SH end 130"
    code, out = run(board.cmd_sh, b, args(lines=["sleep 9"], also=None,
                                          timeout=5.0, verbose=False))
    assert wire.sent == ["sh sleep 9", "sh ^C"]
    assert wire.pending == b"" and code == 130


def test_the_gc_walk_names_a_block_by_the_path_that_holds_it(monkeypatch):
    """`board.py BOARD gcwalk`'s console half climbs a splitter's holders to a
    module (moy_kernel.gc_refs) and names it from there by attribute and
    place; a block that is no object is its owner's storage."""
    class Thing:
        pass

    class Holder:
        pass

    thing = Thing()
    holder = Holder()
    holder.items = [1, 2, thing]
    mod = types.ModuleType("_gwtest")
    mod.holder = holder
    monkeypatch.setitem(sys.modules, "_gwtest", mod)
    storage = 0x10

    def at(o):
        return (id(o) >> 4) & 0x7ffffff
    up = {at(thing): (at(holder.items), 16, "list"),
          at(holder.items): (at(holder), 32, "Holder"),
          at(holder): (at(mod.__dict__), 64, "dict"),
          storage: (at(thing), 32, "Thing")}
    kernel = types.ModuleType("moy_kernel")
    kernel.gc_islands = lambda m: (((0x100, 1 << 20, 4096, at(thing), 0),),
                                   ((0, 0x200, 48, 8192, 8192),))
    kernel.gc_objs = lambda a, n: ((at(thing), 32, "Thing"), (storage, 16, None))
    kernel.gc_refs = lambda a, most=8: (up[a],) if a in up else ()
    monkeypatch.setitem(sys.modules, "moy_kernel", kernel)
    ws = types.SimpleNamespace(_g={})
    exec(board.GCWALK, {"ws": ws})
    out = ws._g["_gw"](4096, 6, 12)
    assert out[0] == "area 0 at 1000: 1024 KiB, largest free 4 KiB"
    assert out[1].startswith("  below") and out[1].endswith(" _gwtest.holder.items[2]"), out[1]
    assert out[2].startswith("island area 0 at 2000: 48 B between 8 KiB and 8 KiB free")
    assert out[3].endswith("Thing        _gwtest.holder.items[2]"), out[3]
    assert out[4].endswith("_gwtest.holder.items[2] > block"), out[4]
