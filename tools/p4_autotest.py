#!/usr/bin/env python3
# Map (grep -n a name to jump there):
#   board_dirs          {ota id: board dir}, discovered from board.toml
#   declared_serial     a board's [serial] block
#   usb_serial_of       the USB serial number behind a tty
#   load_identities     this machine's learned serial -> board map
#   find_port           a board dir -> its serial port
#   add_board_args      the --board/--port pair
#   DeviceError         the board answered `py` with an exception
#   P4Board             the serial driver every board tool goes through
#   P4Board.cmd         one dev command and its reply
#   P4Board.reset       hard reset (CH343 boards only) and wait
#   P4Board.state       the console's state, parsed
#   P4Board.leave_cart  end a cart, leave the board where it was
#   P4Board.pyval       evaluate an expression on the board
#   P4Board.pyexec      run a snippet on the board
#   _tour               the standalone tour `main` runs
"""On-glass P4 test driver: the host half of the serial test harness.

The P4 desktop's serial dev commands (`swipe` / `tap` / `open` / `state` /
`drag` / `run` / `diag`, see firmware/esp32_p4_wifi6_touch_lcd_7b/modules/
moy_runtime.py) exercise the REAL console -- gestures ride the same pointer
feed as the glass, `state` answers with a one-line JSON snapshot -- so a host
script can drive every menu, option and scroll on the actual hardware and
assert on the console's state, not on pixels.

Two entry points:
  * `P4Board` -- the reusable driver (the on-glass suite, tests/glass, builds on it).
  * `python tools/p4_autotest.py [--port auto]` -- a standalone tour:
    boot, open each surface, scroll Settings, report PASS/FAIL + PERF lines.

The board is left rebooted onto the desk afterwards, ready for a human.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys
import time

try:
    import serial
except ImportError:  # pyserial is the `device` extra -- hardware only. The
    serial = None    # data half below must still import under a host suite.

BAUD = 115200
WRITE_TIMEOUT_S = 2.0      # a write that does not drain in this long is a wedged port
# An S3 console's start can end the PC's reading of its port: ESP-IDF tunes the
# 120 MHz flash and PSRAM by sweeping the PLL the USB runs from
# (mspi_timing_by_mspi_delay.c), once the bootloader has read the image. Where
# the board is plugged into the PC itself, nothing is heard from then on until
# the port is opened again, while what is written still arrives. So the port is
# opened again each time this long passes after the bootloader's last line with
# no word but ESP-IDF's own; a console that is heard speaks within 1.6 s.
RESTART_DEAF_S = 2.0
IDF_LOG = re.compile(r"[EWI] \(\d+\) ")
# How long an open port is given to hand over what its board held for it.
OPEN_GRACE_S = 0.05

BOOT_BANNER = "desktop running"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P4_BOARD_DIR = os.path.join(ROOT, "firmware", "esp32_p4_wifi6_touch_lcd_7b")

sys.path.insert(0, ROOT)
from runtime.perf_line import parse_perf                          # noqa: E402


def board_dirs(root=ROOT):
    """Short board name -> its directory, DISCOVERED by globbing board.toml.

    The short name is the board file's own `[board] ota` id -- already inside a
    signed OTA manifest, so a published identifier rather than a nickname. A
    board file with no `ota` id is not a flashable board (`firmware/web_runner`
    is the browser build) and drops out by itself.

    Here rather than in a tool, because every tool that DRIVES a board over
    serial needs it and a hand-kept dict per tool is the shape this repo keeps
    paying for: nothing fails when a board is missing from one -- it simply
    cannot be driven by that tool, and no test notices. (`tools/push_cart.py`
    still carries its own older copy; folding it into this one is a one-line
    follow-up.)"""
    import glob
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import board_config
    out = {}
    for path in sorted(glob.glob(os.path.join(root, "firmware", "*",
                                              "board.toml"))):
        d = os.path.dirname(path)
        name = board_config.load(d).get("board", {}).get("ota")
        if name:
            out[name] = d
    return out


def declared_serial(board_dir=P4_BOARD_DIR):
    """A board's [serial] block: the line state at open, whether it may be
    reset at all, and the upload chunk.

    Every one of these is PER BOARD for a hardware reason and every one is
    load-bearing (see the blocks themselves): an open with the wrong dtr/rts
    chip-resets an S3 under its own handle, a reset pulse on a board that
    declares attach_only strands it, and the P4's flow-control-free UART ring
    silently drops an over-long line. tools/push_cart.py and the on-glass
    suites read the SAME declaration -- hand-writing them per caller is what
    put three copies of the same measurement in the tree.

    Missing keys fall back to the P4's, because a driver that refuses to start
    is worse than one on a default."""
    out = {"dtr": False, "rts": False, "attach_only": False, "chunk": None,
           "usb": None}
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import board_config
        ser = board_config.load(board_dir).get("serial", {})
    except Exception:  # noqa: BLE001 -- any parse/IO failure means "use defaults"
        return out
    out.update({k: v for k, v in ser.items() if k in out})
    return out


def declared_chunk(board_dir=P4_BOARD_DIR, default=256):
    """The board's upload chunk, or `default` if it declares none."""
    return int(declared_serial(board_dir)["chunk"] or default)


def declared_board_id(board_dir=P4_BOARD_DIR):
    """The board's `[board] ota` id ("p4"/"tdeck"/"guition_s3") -- the name the
    board itself answers with (`_ota_build.BOARD`), so it is what identity
    verification compares against. None if the file declares none."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import board_config
        return board_config.load(board_dir).get("board", {}).get("ota")
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------------------
# Which /dev/tty* IS this board? ttyACM numbering shuffles whenever a board
# resets or replugs, and on 2026-08-24 a whole measurement session drove the
# T-Deck believing it was the P4 -- the port number was remembered from two
# days earlier. Resolution is two layers, both data:
#   1. the [serial] usb id (vid:pid) narrows the candidates -- it fully
#      resolves the P4 (the only CH343), and CANNOT split the two S3s (both
#      are the SoC's own 303a:1001);
#   2. the board's own `_ota_build.BOARD` answer settles it -- asked over the
#      dev channel, which is also what P4Board.verify_board() re-checks after
#      every attach/reset, so even an explicit --port is caught when it points
#      at the wrong board.
# ---------------------------------------------------------------------------


def _usb_node(port, sys_tty):
    """The sysfs directory of the USB device behind a tty, or None. Walks up
    from the tty's node to the first ancestor carrying idVendor/idProduct --
    the interface sits one or two levels below it."""
    node = os.path.realpath(os.path.join(
        sys_tty, os.path.basename(os.path.realpath(str(port))), "device"))
    for _ in range(6):
        if (os.path.exists(os.path.join(node, "idVendor"))
                and os.path.exists(os.path.join(node, "idProduct"))):
            return node
        nxt = os.path.dirname(node)
        if nxt == node:
            break
        node = nxt
    return None


def _read(node, name):
    try:
        with open(os.path.join(node, name)) as f:
            return f.read().strip()
    except OSError:
        return None


def usb_id_of(port, sys_tty="/sys/class/tty"):
    """The "vid:pid" of the USB device behind a tty, or None (not USB, or not
    Linux)."""
    node = _usb_node(port, sys_tty)
    if node is None:
        return None
    vid, pid = _read(node, "idVendor"), _read(node, "idProduct")
    if vid is None or pid is None:
        return None
    return "%s:%s" % (vid.lower(), pid.lower())


def usb_serial_of(port, sys_tty="/sys/class/tty"):
    """The USB serial number behind a tty (`ID_SERIAL_SHORT`), or None. On
    the SoC-USB boards it is the chip's MAC, the same string running and in
    the ROM loader, so it names a physical board without opening its port."""
    node = _usb_node(port, sys_tty)
    return None if node is None else _read(node, "serial")


def serial_ports():
    """The serial device nodes worth considering, sorted."""
    import glob
    return sorted(glob.glob("/dev/ttyACM*") + glob.glob("/dev/ttyUSB*"))


def identities_path():
    """Where this machine's learned serial -> board map lives (`tools/board.py`
    writes it)."""
    if os.environ.get("MOYBYTE_BOARDS_FILE"):
        return os.environ["MOYBYTE_BOARDS_FILE"]
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "moybyte", "boards.json")


def load_identities():
    try:
        with open(identities_path()) as f:
            got = json.load(f)
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def _probe_identity(port, board_dir, log):
    """Attach to `port` with `board_dir`'s line discipline and ask who it is.
    Only ever called for attach_only declarations, where an open is side-effect
    free; opening a CH343 reboots its board, which a resolver must not do to a
    bystander."""
    try:
        b = P4Board(port, board_dir=board_dir)
    except Exception as exc:  # noqa: BLE001 -- busy/permission -> not this one
        log("  %s: cannot open (%s)" % (port, exc))
        return None
    try:
        b.drain(0.6)
        return b.identify(timeout=4.0)
    except Exception as exc:  # noqa: BLE001 -- a port that will not drain
        log("  %s: no answer (%s)" % (port, exc))
        return None
    finally:
        b.close()


def find_port(board_dir=P4_BOARD_DIR, log=None, ports=None, usb_of=None,
              prober=None, serial_of=None, owners=None):
    """Resolve a board directory to the serial port it is plugged into.

    Raises RuntimeError with the full candidate picture on anything short of
    one confident answer -- a guessed port is exactly the bug this exists to
    remove. A port whose USB serial number already names a board
    (`load_identities`) is settled without an open: it is returned when it is
    this board and never probed when it is another -- the Zero has no dev
    channel, and a probe is a stray line on its bare REPL.
    `ports`/`usb_of`/`prober`/`serial_of`/`owners` are injectable for the host
    tests."""
    log = log or (lambda s: None)
    ser = declared_serial(board_dir)
    want_usb = ser.get("usb")
    if not want_usb:
        raise RuntimeError(
            "%s declares no [serial] usb id -- cannot resolve a port for it"
            % board_dir)
    usb_of = usb_of or usb_id_of
    allp = list(ports) if ports is not None else serial_ports()
    cands = [p for p in allp if usb_of(p) == want_usb]
    if not cands:
        raise RuntimeError(
            "no serial port matches %s's usb id %s (saw: %s)"
            % (board_dir, want_usb,
               ", ".join("%s=%s" % (p, usb_of(p)) for p in allp) or "none"))
    want_id = declared_board_id(board_dir)
    serial_of = serial_of or usb_serial_of
    owners = load_identities() if owners is None else owners
    named = {p: owners.get(serial_of(p)) for p in cands}
    mine = [p for p in cands if want_id and named[p] == want_id]
    if len(mine) == 1:
        log("resolved %s -> %s (usb serial)" % (board_dir, mine[0]))
        return mine[0]
    others = ["%s=%s" % (p, named[p]) for p in cands if named[p]]
    cands = [p for p in cands if not named[p]]
    if not cands:
        raise RuntimeError(
            "every %s port belongs to another board by its serial number (%s) "
            "-- is %s plugged in?" % (want_usb, ", ".join(others), want_id))
    if len(cands) == 1:
        # Unique on the bus -- but NOT necessarily unique by design: both S3s
        # declare 303a:1001, so with one of them unplugged the survivor
        # "uniquely" matches the OTHER board's name too. Where asking is free
        # (attach_only), ask; a mismatch is an answer, and a silent board is
        # accepted here because verify_board() re-checks downstream.
        if ser.get("attach_only") and want_id:
            prober = prober or (lambda q: _probe_identity(q, board_dir, log))
            got = prober(cands[0])
            if got is not None and got != want_id:
                raise RuntimeError(
                    "the only %s port (%s) answers as %r, not %r -- is that "
                    "board plugged in?" % (want_usb, cands[0], got, want_id))
            log("resolved %s -> %s (usb %s, identity %s)"
                % (board_dir, cands[0], want_usb, got or "unconfirmed"))
        else:
            log("resolved %s -> %s (usb %s)" % (board_dir, cands[0], want_usb))
        return cands[0]
    # Twins on the bus. Ask each -- but only where an open is side-effect free.
    if not ser.get("attach_only"):
        raise RuntimeError(
            "%d ports share usb id %s (%s) and this board's open is not "
            "side-effect free, so probing would reboot bystanders -- pass "
            "--port explicitly" % (len(cands), want_usb, ", ".join(cands)))
    if not want_id:
        raise RuntimeError(
            "%d ports share usb id %s and %s declares no [board] ota id to "
            "tell them apart" % (len(cands), want_usb, board_dir))
    prober = prober or (lambda p: _probe_identity(p, board_dir, log))
    seen = {}
    for p in cands:
        seen[p] = prober(p)
        log("  probed %s -> %s" % (p, seen[p]))
        if seen[p] == want_id:
            return p
    raise RuntimeError(
        "no candidate answered as %r: %s -- is that board's desktop running?"
        % (want_id, ", ".join("%s=%s" % kv for kv in seen.items())))


def add_board_args(ap):
    """The `--board`/`--port` pair every tool that drives a board over serial
    takes, so that all of them take the SAME one.

    --board has no default. The line state at open is per board and OPPOSITE:
    the Waveshare P4's external CH343 opens with both lines LOW, while the
    other four carry their USB serial ON the SoC, where that same open is a
    CHIP RESET -- after which the device re-enumerates under the open handle
    and every read returns nothing, forever. A default here picks one of those
    disciplines for a board somebody did not name.

    --port resolves from that board's own [serial] usb id, because those four
    share 303a:1001 and the ttyACM numbers shuffle across replugs."""
    ap.add_argument("--board", required=True, choices=sorted(board_dirs()),
                    help="which board to drive (its [board] ota id) -- no "
                         "default: a wrong guess at the line state chip-resets "
                         "every board but the Waveshare P4")
    ap.add_argument("--port", default="auto",
                    help="serial port, or 'auto' (default): resolve it from "
                         "the board's [serial] usb id -- ttyACM numbers "
                         "shuffle across replugs")


def board_from_args(args, **kw):
    """A driver for the board `add_board_args` parsed, opened the way that
    board's own [serial] block declares."""
    return P4Board(args.port, board_dir=board_dirs()[args.board], **kw)


class DeviceError(RuntimeError):
    """The board answered a `py` command with an exception (or with nothing).

    Carries the device's OWN text, so a failure on the far side is reported by
    the board's words rather than by the absence of a value."""


# What an ESP32 prints when it resets: the IDF's restart line and the ROM's
# banner, either of which a reset that cut a line short still leaves whole.
RESET_MARKS = ("Rebooting...", "ESP-ROM:", "rst:0x")
# The lines that name why, ahead of them.
CRASH_MARKS = ("task_wdt: Task watchdog got triggered", "Guru Meditation",
               "abort() was called", "panic", "Brownout")


def reset_in(lines):
    """The reset among `lines` as one phrase naming its cause, or None."""
    if not any(m in ln for ln in lines for m in RESET_MARKS):
        return None
    why = next((ln.strip() for ln in lines if any(m in ln for m in CRASH_MARKS)), None)
    return "the board reset" + (": " + why if why else "")


def value_of(text):
    """The value a board's repr stands for. A console over the network answers
    too, so its text is data: nothing in it runs on this PC."""
    text = text.strip()
    if text.startswith("bytearray(") and text.endswith(")"):
        return bytearray(ast.literal_eval(text[10:-1]))
    return ast.literal_eval(text)


def heads(line, token):
    """Whether `token` heads `line` as a reply's first word: the line starts
    with it, and a token that ends in a letter or digit ends there too ("PY"
    heads "PY 2" and "PY ERR ...", never "PYX" or "MPY: soft reboot")."""
    if not line.startswith(token):
        return False
    if not token or not token[-1].isalnum() or len(line) == len(token):
        return True
    nxt = line[len(token)]
    return not (nxt.isalnum() or nxt == "_")


# The fields leave_cart reads (`state`'s keys): the run, the kernel's front,
# the panel a stopped run leaves, the desk, and the frames drawn, which an
# idle desk leaves where they were.
LEAVE_KEYS = ("cart", "front", "screen", "desk", "frames")


class P4Board:
    """Serial driver for the P4 desktop's dev commands."""

    def __init__(self, port, log=None, timeout=0.2, dtr=None, rts=None,
                 chunk=None, board_dir=None, ser=None):
        """`board_dir` supplies dtr/rts/chunk/attach_only from that board's
        [serial] block; explicit arguments still win. Without one the P4's
        defaults apply -- it is the board this driver was written for.

        `ser` takes an already-open serial-like object instead of opening the
        port -- how the host tests drive the reply reader (read/write/flush and
        a `port` name are the whole contract) with no board on the desk."""
        decl = declared_serial(board_dir or P4_BOARD_DIR)
        self.board_dir = board_dir or P4_BOARD_DIR
        self.log = log if log is not None else (lambda s: None)
        self.attach_only = bool(decl["attach_only"])
        self.expect_board = declared_board_id(board_dir or P4_BOARD_DIR)
        self.last_error = None    # why the last `py` round trip yielded nothing
        self.reset_seen = None    # the reset the last `cmd` saw instead of a reply
        self._line_state = (bool(decl["dtr"]) if dtr is None else dtr,
                            bool(decl["rts"]) if rts is None else rts)
        if ser is not None:
            self.ser = ser
            self._init_reader(chunk or decl["chunk"])
            return
        if port and port.startswith("net:"):
            # a paired console over the network, for the verb board.py allowed
            import board_net
            self.ser = board_net.Line(port[len("net:"):])
            self._init_reader(chunk or decl["chunk"])
            return
        if self.expect_board:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import board_session
            board_session.refuse_if_other(self.expect_board)
        if port in (None, "auto"):
            port = find_port(board_dir or P4_BOARD_DIR, log=self.log)
        if serial is None:
            raise RuntimeError(
                "driving a board needs pyserial: pip install -e '.[device]'")
        self.ser = serial.Serial()
        self.ser.port = port
        self.ser.baudrate = BAUD
        self.ser.timeout = timeout
        # A USB-Serial/JTAG port whose board is not draining its console
        # accepts the open and then blocks the first write forever; a bounded
        # write turns that into an exception the caller can report.
        self.ser.write_timeout = WRITE_TIMEOUT_S
        # One driver per port. Two readers on one tty split its bytes between
        # them: on 2026-09-28 a second open of a port an on-glass suite held
        # read "multiple access on port" on one side and "no STATE reply" on
        # the other. The lock makes the second open fail at once instead.
        self.ser.exclusive = True
        # The line state AT OPEN is board-specific and load-bearing:
        #   P4 (CH343, external USB-UART): dtr/rts LOW, so opening never
        #     glitches the auto-reset circuit (reset is explicit, below).
        #   T-Deck (USB-Serial/JTAG, on the SoC): the OPPOSITE -- an open with
        #     both lines LOW is a CHIP RESET (rst:0x15 USB_UART_CHIP_RESET,
        #     measured 2026-08-17), after which the USB device re-enumerates
        #     under the open handle and every read returns nothing forever.
        #     Opening with both HIGH (pyserial's default, what miniterm does)
        #     attaches to the running console cleanly.
        self._open()
        self._init_reader(chunk or decl["chunk"])

    def _open(self):
        # ORDER, not just state: the kernel raises BOTH lines when the tty
        # opens, and pyserial then applies dtr before rts. On the CH343 board
        # lowering DTR while RTS is still raised IS the auto-reset circuit's
        # EN pulse -- the P4 power-cycled on every open and spent 60s booting
        # before it could answer. So open with DTR
        # raised, let pyserial lower RTS, then lower DTR; both end where the
        # board declared them and reset() still works from that rest state.
        want_dtr, want_rts = self._line_state
        self.ser.dtr = True
        self.ser.rts = want_rts
        self.ser.open()
        if not want_dtr:
            self.ser.dtr = False

    def reopen(self, port=None):
        """The port opened again (at `port`, else where it was) in the line
        state it was opened in: an attach-only board reset through esptool
        re-enumerates under the closed handle, and this driver goes on with
        its transcript."""
        self.ser.close()
        if port is not None:
            self.ser.port = port
        self._open()
        self._buf = b""
        self._fresh = True

    def _init_reader(self, chunk):
        self._buf = b""
        self._fresh = True        # nothing asked yet (_end_leftover)
        self._entered = None      # a restart not spoken after yet: since when (_pump)
        self.lines = []           # full transcript (PERF lines included)
        # Per instance, because the boards' rings differ (see declared_serial).
        if chunk:
            self.CHUNK = int(chunk)

    def close(self):
        self._end_line()
        self.ser.close()

    # -- plumbing ---------------------------------------------------------

    # One write per line, on every board. The USB boards backpressure; the
    # Waveshare P4's UART has no flow control, and its 4 KB stdin ring
    # (tools/patch_stdin_ring.py) holds a whole harness line -- a `pyexec`
    # chunk at twice its size, escaped -- while a heap collection stalls the
    # reader.
    def _write_line(self, text):
        if self._fresh:
            self._end_leftover()
        self.ser.write(text.encode() + b"\n")
        self.ser.flush()

    def _end_leftover(self):
        """Before an open port's first question: the start of a reply its last
        driver closed on, taken as a line of its own. A USB-Serial/JTAG board
        keeps the one packet (64 bytes) nobody read in its endpoint and drops
        the rest of the line with its newline, so the packet comes at the next
        open, and the first reply would stand behind it on one line. Only
        then: later, an unended line is a reply on its way."""
        self._fresh = False
        time.sleep(OPEN_GRACE_S)
        if getattr(self.ser, "in_waiting", 0):
            self._pump()
        self._end_line()

    def _end_line(self):
        """What has come of a line with no end yet, taken as a line."""
        if self._buf:
            line = self._buf.decode("utf-8", "replace")
            self._buf = b""
            self.lines.append(line)
            self.log(line)

    def _pump(self):
        # ASK HOW MUCH IS THERE FIRST. `pyserial.read(n)` loops until it has n
        # bytes or the port timeout expires -- it does not return early on a
        # short read -- so `read(4096)` against a board that answered with one
        # 20-byte line costs the WHOLE 200ms timeout. That is most of the 201ms
        # a round trip was measured at, and it is paid once per window of a
        # cart push. `in_waiting` turns the common case into an exact read that
        # returns at once; read(1) is the wait when nothing has arrived yet.
        try:
            avail = min(self.ser.in_waiting, 4096)
        except Exception:  # noqa: BLE001 -- a fake/closed port: fall back
            avail = 0
        chunk = self.ser.read(avail or 1)
        if not chunk:
            if self._entered is not None and time.time() - self._entered > RESTART_DEAF_S:
                self._entered = time.time()
                self.reopen()
            return
        self._buf += chunk
        while b"\n" in self._buf:
            raw, self._buf = self._buf.split(b"\n", 1)
            line = raw.decode("utf-8", "replace").rstrip("\r")
            self.lines.append(line)
            self.log(line)
            if self.attach_only and line.startswith("entry 0x"):
                self._entered = time.time()
            elif line and not IDF_LOG.match(line):
                self._entered = None

    def drain(self, secs):
        """Pump serial for `secs`; returns the lines that arrived."""
        n0 = len(self.lines)
        end = time.time() + secs
        while time.time() < end:
            self._pump()
        return self.lines[n0:]

    def wait_line(self, needle, timeout=10.0, head=False):
        """Pump until a line containing `needle` arrives; returns it or None.
        `head`: only a line `needle` heads (`heads`), as a reply's token does."""
        n0 = len(self.lines)
        end = time.time() + timeout
        while time.time() < end:
            self._pump()
            for line in self.lines[n0:]:
                if heads(line, needle) if head else needle in line:
                    return line
                n0 += 1
        return None

    def cmd(self, text, wait_for=None, timeout=8.0, retry=True):
        """Send one dev command; optionally wait for an echo line: the first
        line `wait_for` heads (`heads`), so another line that only contains
        it (`MPY: soft reboot` for "PY") is never taken for the reply.

        A reply goes missing every so often -- measured at 2 in 5 for one size
        and 0 in 5 for six others, so it is loss, not truncation, and no chunk
        size avoids it. One resend costs 200ms and turns a failed suite into a
        passing one.

        THE RESEND IS ONLY SAFE FOR IDEMPOTENT COMMANDS, because a lost REPLY
        does not mean the command did not run. Every caller here is a probe, an
        assignment or an exec of an already-uploaded buffer; the one place that
        was not -- pyexec's `ws._up += part` -- is now an indexed store for
        exactly this reason. Pass retry=False for anything that accumulates.

        A board that RESET while the command ran is not resent to: the console
        that would answer is a fresh one, without whatever the command's
        predecessors set up, so its answer would name the wrong failure (a
        task-watchdog reset under an upload's exec once read as "no attribute
        '_up'"). `reset_seen` then names the reset, and the reply is None."""
        n0 = len(self.lines)
        self.reset_seen = None
        self._write_line(text)
        if wait_for is None:
            wait_for = "REMOTE"
        line = self.wait_line(wait_for, timeout, head=True)
        if line is None:
            self.reset_seen = reset_in(self.lines[n0:])
        if line is None and retry and self.reset_seen is None:
            self.log("no reply; resending: " + text[:60])
            self._write_line(text)
            line = self.wait_line(wait_for, timeout, head=True)
        return line

    # -- lifecycle --------------------------------------------------------

    # 60, not 40: a 75-cart store boots to the desk in 36.2s freshly flashed and
    # 39.2s once anything has been written to it (measured 2026-09-05, dev
    # 5b244b6), so a 40s budget left under a second of margin on a real store.
    #
    # AND THAT NUMBER IS A CONTRACT ON WHAT A BOOT MAY DO, not a dial to turn
    # when a boot gets slower. A picture-format migration was added to the store
    # door on 2026-09-07 and a Guition reproducing its first boot after the flash
    # spent 196 SECONDS in it before the "loading cartridges" lines even began --
    # about 15s per 320x240 cover on the S3's compressor. The fix was to delete
    # the pass, not to widen this: a boot that outgrows a minute has stopped
    # being a boot, and a budget wide enough to hide it is also wide enough to
    # make a dead board take two minutes to say so.
    def reset(self, boot_timeout=60.0, settle=3.0):
        """Hard-reset via the CH343 RTS pulse and wait for the desktop.

        CH343-ONLY. On a board whose USB-Serial/JTAG is on the SoC the pulse
        re-enumerates the USB device under this open handle and every read
        afterwards returns nothing, forever -- indistinguishable from a dead
        board. Those boards declare attach_only in their [serial] block.

        WHEN THERE IS NO RESET TO GIVE. An attach-only board that has gone
        silent is normally revived with a Ctrl-D soft reset, but ONLY once
        `>>>` has appeared -- sent into a desktop that has not reached the
        prompt yet (straight after `quit`) it is swallowed, and the board then
        answers nothing, Ctrl-C included. That wedge is not a serial state this
        driver can talk its way out of: close the port and run
        `esptool --port <port> --after hard_reset read_mac`, which drives the
        SoC's USB-JTAG rather than the running app -- the port node survives,
        the open handle does not, so re-attach afterwards."""
        if self.attach_only:
            raise RuntimeError(
                "this board declares attach_only: it is attached to, never "
                "reset (its USB serial is on the SoC -- a reset strands the "
                "handle)")
        self.ser.rts = True
        time.sleep(0.1)
        self.ser.rts = False
        line = self.wait_line(BOOT_BANNER, timeout=boot_timeout)
        if line is None:
            raise RuntimeError("P4 did not reach the desktop after reset")
        self.drain(settle)        # splash + first frames
        self.verify_board()
        return line

    def identify(self, timeout=6.0):
        """What the board says it IS: its `_ota_build.BOARD` ("p4"/"tdeck"/
        "guition_s3" -- the same id a signed OTA manifest names). One short
        line, so it is chunk-safe on every board. None if it does not answer
        (channel not armed, or a pre-#53-stamp image)."""
        got = self.pyval('__import__("_ota_build").BOARD', timeout=timeout)
        return got if isinstance(got, str) else None

    def verify_board(self, strict=True):
        """Compare the board's own identity against the board_dir this driver
        was configured for. A POSITIVE mismatch raises -- driving board A with
        board B's line discipline, chunk size and expectations is precisely the
        2026-08-24 bug (a session measured the T-Deck as "the P4" after the
        ttyACM numbers shuffled). A board that does not ANSWER only warns:
        identity needs a running desk, and half this driver's callers attach to
        boards in unknown states."""
        want = self.expect_board
        if not want:
            return None
        got = self.identify()
        if got is None:
            self.log("identity unverified: %s did not answer (expected %r)"
                     % (self.ser.port, want))
            return None
        if got != want and strict:
            raise RuntimeError(
                "wrong board on %s: it answers as %r, this driver is set up "
                "for %r -- the ttyACM numbering has probably shuffled "
                "(port=auto resolves it)" % (self.ser.port, got, want))
        return got

    # -- verbs ------------------------------------------------------------

    def state(self, timeout=8.0, keys=None):
        """The `state` snapshot as a dict (see moy_runtime._remote_state),
        or only its fields `keys`: a poll asks for the fields it waits on,
        a short line where the whole snapshot is kilobytes through the
        board's console (a run in the kernel's front answers its own whole
        state either way).
        A probe, so a missing reply is asked again once, as `cmd` asks. The
        snapshot ends where its JSON does: a line the kernel prints from the
        other core can land before its newline."""
        line = self.cmd("state" + (" " + ",".join(keys) if keys else ""),
                        wait_for="STATE ", timeout=timeout)
        if line is None:
            raise RuntimeError("no STATE reply")
        return json.JSONDecoder().raw_decode(line.split("STATE ", 1)[1].lstrip())[0]

    def leave_cart(self, settle=0.8):
        """End a running cart and leave the board where it was found. On the
        windowed tier `ws.spine.exit()` from a cart goes home, which in console mode
        is the bare launcher with the desk parked beneath it, so an attach-only
        board -- nothing resets it at open -- would read `desk` False on every
        test of its suite (six failures from one leftover on the Guition P4,
        2026-09-22). So: exit only when a cart is up, and reopen the desk if
        there was one.
        `desk` is None on a fullscreen tier, which is the "no desk to put
        back" answer and never a 0."""
        st = self.state(keys=LEAVE_KEYS)
        if not st.get("cart"):
            return
        if st.get("front"):
            # A run the kernel drives (native/moy_play's front): its `state`
            # is the kernel's, which knows no desk, and the console's frame
            # is not running to take `ws.spine.exit()`. The kernel's `end`
            # closes it the way the hold does; a windowed tier gets its desk
            # back.
            # Its end is the front's: on the windowed tier the desk comes back
            # with the cart still its open project (`state`'s `cart`), so the
            # wait is for the front to go, not the cart.
            self.cmd("end", wait_for="REMOTE")
            st = self._settle(lambda s: not s.get("front"), settle)
            if st.get("desk") is False:
                self.pyexec("ws.home.open_desk()")
                self._settle(lambda s: s.get("desk"), settle)
            return
        had_desk = st.get("desk")
        self.pyexec("ws.spine.exit()")
        # The close lands over a few frames, so poll the stack rather than
        # sleep: a fixed wait once read the cart as still up, put no desk
        # back, and the desk went a frame later (2026-09-22).
        st = self._settle(lambda s: not s.get("cart"), settle)
        if had_desk and not st.get("desk"):
            self.pyexec("ws.home.open_desk()")
            self._settle(lambda s: s.get("desk"), settle)

    def _settle(self, done, settle, timeout=6.0):
        """Poll `state` until `done(state)` or `timeout`, then read it again
        a beat later until two reads agree, within `settle`, so the next
        command lands on a still desk: a close lands over a few frames, the
        desk once went a frame after the cart did, and a run launched while
        the desk still draws takes the kernel's front a console frame late.
        The frames drawn are among the fields read, so two reads agree once
        the desk has stopped drawing."""
        end = time.time() + timeout
        st = self.state(keys=LEAVE_KEYS)
        while not done(st) and time.time() < end:
            self.drain(0.25)
            st = self.state(keys=LEAVE_KEYS)
        quiet = time.time() + settle
        while True:
            self.drain(0.2)
            again = self.state(keys=LEAVE_KEYS)
            if again == st or time.time() >= quiet:
                return again
            st = again

    def tap(self, x, y, settle=0.4):
        self.cmd("tap %d %d" % (x, y))
        self.drain(settle)

    def swipe(self, x0, y0, x1, y1, frames=20, timeout=15.0):
        """Synthetic touch gesture; blocks until the playback finishes."""
        self.cmd("swipe %d %d %d %d %d" % (x0, y0, x1, y1, frames))
        if self.wait_line("swipe done", timeout) is None:
            raise RuntimeError("swipe never finished")
        self.drain(0.3)

    def swipe_async(self, x0, y0, x1, y1, frames=200):
        """Start a swipe and return immediately, so the caller can probe the
        console MID-gesture (the only way to observe gesture-only state such as
        the desk-cache serve or the chrome freeze). Spread the travel over many
        frames to keep it moving while you sample; finish with
        wait_line("swipe done"). NB a ZERO-motion hold does not count as a
        content gesture -- the scroll region reports one only once the finger
        travels -- so pass a real distance."""
        self.ser.write(("swipe %d %d %d %d %d\n"
                        % (x0, y0, x1, y1, frames)).encode())
        self.ser.flush()

    def open(self, what, timeout=8.0):
        """`open settings|projects|appearance|wifi`; returns the echo line."""
        return self.cmd("open %s" % what, timeout=timeout)

    # -- the `py` probe hook ----------------------------------------------

    # Multi-line snippets upload in chunks and exec once. ONE ROUND TRIP COSTS
    # ~200ms (measured 2026-08-07 -- the device answers one command per frame),
    # so the chunk is sized for round trips, and a reply that goes missing at
    # any size is `cmd`'s one retry, not a reason to shrink it. On a UART board
    # the stdin ring bounds it too: a byte that arrives with the ring full is
    # dropped with no error, and a corrupted chunk surfaces as `SyntaxError:
    # invalid syntax` or `ValueError: incorrect padding`, which names nothing
    # that is wrong.
    #
    # So the size is READ from the board's own [serial] declaration rather than
    # kept as a second copy of the number. The literal below is only the
    # fallback for a checkout where board.toml cannot be read.
    CHUNK = declared_chunk()          # the P4's; USB boards pass their own

    def _fail(self, why, strict):
        """Record why a `py` round trip produced no value -- and, when the
        caller asked, RAISE it.

        The device answers an exception with its own text (`PY ERR NameError:
        name 'verify_sig' isn't defined`), and until 2026-08-27 this driver
        discarded it: a device exception, a lost reply and an unparseable value
        were all the same None. So the far side asserted `None is False`, named
        nothing, and three OTA tests were misfiled for a fortnight as a flaky
        upload while the wire said NameError once per command. Three outcomes,
        three messages."""
        self.last_error = why
        self.log("device: " + why)
        if strict:
            raise DeviceError(why)
        return None

    def pyval(self, expr, timeout=30.0, strict=False):
        """Evaluate a short expression on the device; returns the repr'd value
        (`value_of`), or None if the device raised / never answered.

        `strict=True` raises DeviceError carrying the device's own text instead
        -- use it wherever None is not a legal answer, which is every caller
        that goes on to assert on the result. Default False because
        `identify()` and the probe callers read None as "this board did not
        answer", which is data."""
        self.last_error = None
        line = self.cmd("py " + expr, wait_for="PY", timeout=timeout)
        if line is None:
            return self._fail(self.reset_seen or "no reply to `py %s` within %gs"
                              % (expr[:120], timeout), strict)
        if "PY ERR" in line:
            return self._fail(line.strip(), strict)
        try:
            return value_of(line.split("PY ", 1)[1])
        except Exception as exc:  # noqa: BLE001
            return self._fail("unparseable reply %r (%s)"
                              % (line[:120], exc), strict)

    def _idempotent(self, text, timeout, tries=3):
        """`cmd` for a `py` line that is safe to run twice, sent again while
        the board answers nothing or PY ERR: on the Waveshare P4's UART a
        dropped byte turns the line into one the board rejects. The last
        answer, or None."""
        line = None
        for _ in range(tries):
            line = self.cmd(text, wait_for="PY", timeout=timeout)
            if (line is not None and "PY ERR" not in line) or self.reset_seen:
                return line
        return line

    def pyexec(self, code, timeout=30.0, strict=False):
        """Run a multi-line snippet on the device (`ws`/`wm`/`pointer` in scope),
        uploaded in RX-safe chunks. Returns True if it ran clean, and leaves the
        reason on `self.last_error` otherwise (`strict=True` raises it).

        Snippets share ONE persistent namespace (`ws._g`), so a later upload can
        use names an earlier one defined. The device's `py` handler builds a
        FRESH env per command, which silently broke composed probes: a helper
        defined by upload A referencing a module imported by upload B raised
        NameError once per frame (measured 2026-07-26 -- an empty profile)."""
        self.last_error = None
        code = code.strip("\n")
        if len(code) <= self.CHUNK and "\n" not in code:
            line = self.cmd("py " + code, wait_for="PY", timeout=timeout)
            if line is None:
                self._fail("no reply to `py %s`" % code[:120], strict)
                return False
            if "PY ERR" in line:
                self._fail(line.strip(), strict)
                return False
            return True
        # NB: plain getattr-or, not ws.__dict__.setdefault -- a MicroPython
        # instance __dict__ is not a full dict (no setdefault; raises TypeError).
        for setup in ("py setattr(ws, '_up', {}) or 1",
                      "py ws._g = getattr(ws, '_g', None) or {}; "
                      "ws._g.update({'ws': ws, 'wm': ws.wm})"):
            line = self._idempotent(setup, timeout)
            if line is None or "PY ERR" in line:
                self._fail("upload setup failed: %s"
                           % (line or self.reset_seen or "no reply").strip(), strict)
                return False
        # A DICT keyed by chunk index, not a string being appended to: `+=` is
        # not idempotent, so a resend after a lost reply would double a chunk
        # and exec a corrupted snippet. Indexed stores make the resend a no-op.
        for k, i in enumerate(range(0, len(code), self.CHUNK)):
            part = code[i:i + self.CHUNK]
            store = "py ws._up.__setitem__(%d, %r) or 1" % (k, part)
            line = self.cmd(store, wait_for="PY", timeout=timeout)
            if line is None:
                self._fail("chunk %d: %s" % (k, self.reset_seen or "no reply"), strict)
                return False
            if "PY ERR" in line:
                again = self.cmd(store, wait_for="PY", timeout=timeout) or ""
                if again.startswith("PY") and "PY ERR" not in again:
                    continue
                self._fail("chunk %d rejected: %s" % (k, line.strip()), strict)
                return False
        line = self.cmd(
            "py exec(''.join(ws._up[k] for k in sorted(ws._up)), ws._g)",
            wait_for="PY", timeout=timeout)
        if line is None:
            self._fail(self.reset_seen or "no reply to the upload's exec within %gs"
                       % timeout, strict)
            return False
        if "PY ERR" in line:
            self._fail(line.strip(), strict)
            return False
        return True

    def perf_lines(self, since=0):
        """Every PERF sample seen since `since`.

        Through `perf_line.parse_perf`, which strips the diag ring's
        `Moybyte <uptime> ` stamp: this used to be `startswith("PERF ")`, and
        the T-Deck rings every sample, so that board's samples were silently
        dropped by both readers from the day it had any (#206 item 2)."""
        return [ln for ln in self.lines[since:] if parse_perf(ln) is not None]

    # -- geometry helpers -------------------------------------------------

    def settings_geometry(self, st=None):
        """Screen-space geometry of the Settings page from a state snapshot:
        (center_x, y_at(f) -- the screen y a fraction f down the content --,
        the content's height). Needs the settings window open."""
        st = st or self.state()
        win = st["wins"]["settings"]
        c = st["settings"]["content"]        # window-local [x, y, w, h]
        ox, oy = win[0] + 1, win[1] + 1 + win[4]   # content origin on screen
        cx = ox + c[0] + c[2] // 2

        def y_at(f):
            return oy + c[1] + int(f * c[3])

        return cx, y_at, c[3]

    @staticmethod
    def settings_scrolled(st):
        """How far Settings' page has scrolled since it opened: how far its
        focused row (which a drag leaves focused) moved up."""
        s = st.get("settings") or {}
        box = s.get("focus_box")
        return None if box is None else box[1]

    def swipe_settings(self, st=None, frames=25):
        """Drag the Settings page up by half its content's height, from two
        thirds of the way down it."""
        st = st or self.state()
        cx, y_at, _h = self.settings_geometry(st)
        self.swipe(cx, y_at(2 / 3), cx, y_at(1 / 6), frames=frames)


# ---------------------------------------------------------------------------
# Standalone tour
# ---------------------------------------------------------------------------

def _tour(board):
    """The standard console tour: boot, surfaces, scroll, wifi. Returns a
    list of (name, ok, detail) results."""
    results = []

    def check(name, ok, detail=""):
        results.append((name, bool(ok), detail))
        print("%-38s %s  %s" % (name, "PASS" if ok else "FAIL", detail))

    board.reset()
    st = board.state()
    check("boot: desk world, no windows",
          st.get("desk") is True and not st.get("order"),
          "desk=%s order=%s" % (st.get("desk"), st.get("order")))
    check("boot: wifi status readable", "wifi_err" not in st,
          str(st.get("wifi", st.get("wifi_err"))))

    board.cmd("diag 1")
    board.open("settings")
    board.drain(0.5)
    st = board.state()
    check("open settings -> window", "settings" in st.get("order", ()),
          str(st.get("order")))

    # Scroll a page of it (the time zones): swipe it up, expect its rows to move up and STAY
    # there after the release (the on-glass "thrown back to the start" bug).
    board.cmd("py ws.settings_layer.open_page('tz')")
    board.drain(1.0)
    st = board.state()
    y0 = board.settings_scrolled(st)
    board.swipe_settings(st)
    st = board.state()
    y1 = board.settings_scrolled(st)
    check("settings rows scroll on swipe", y0 is not None and y1 is not None and y1 < y0,
          "focus y %s -> %s" % (y0, y1))
    board.drain(1.0)
    st2 = board.state()
    check("scroll position survives release", board.settings_scrolled(st2) == y1,
          "focus y=%s (was %s)" % (board.settings_scrolled(st2), y1))

    line = board.open("appearance")
    board.drain(0.5)
    st = board.state()
    check("appearance opens", "settings" in st.get("order", ()),
          line)

    board.open("projects")
    board.drain(6.0)              # cover pop-in settles
    st = board.state()
    check("projects opens", "projects" in st.get("order", ()), str(st.get("order")))

    n0 = len(board.lines)
    board.drain(4.0)
    perf = board.perf_lines(n0)
    check("idle PERF flows", len(perf) >= 1,
          perf[-1] if perf else "no PERF lines")
    return results


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", default="auto",
                    help="serial port, or 'auto' (default): resolve from the "
                         "board's [serial] usb id -- ttyACM numbers shuffle")
    ap.add_argument("--verbose", action="store_true",
                    help="echo every serial line")
    args = ap.parse_args()
    log = (lambda s: print("  | " + s)) if args.verbose else None
    board = P4Board(args.port, log=log)
    try:
        results = _tour(board)
    finally:
        try:                       # leave the board fresh on the desk
            board.ser.write(b"\r\x03")
            time.sleep(0.5)
            board.ser.write(b"\x04")
            board.drain(1.0)
        except Exception:  # noqa: BLE001
            pass
        board.close()
    failed = [r for r in results if not r[1]]
    print("\n%d/%d passed" % (len(results) - len(failed), len(results)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
