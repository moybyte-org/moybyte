#!/usr/bin/env python3
# Map (grep -n a name to jump there):
#   BoardError                        a step that cannot go on, said so a person can act
#   NoDesk                            a desk wait that ran out, and whether the board was booting
#   OnTheFloor                        a desk wait that found the kernel's recovery floor
#   -- the boards and their declarations  boards, board_file, is_console
#   -- which port: facts that need no open  learn, holders, port_table, claim, resolve
#   -- opening a board                refuse_if_held, attach, stable
#   -- verbs                          cmd_state, cmd_py, cmd_sh, cmd_run, cmd_desk, cmd_perf, cmd_pmem, cmd_tail
#   -- the picture on the glass       grab, cmd_shot
#   -- the ports                      cmd_ports
#   -- reset, flash, wait             wait_for_desk, esptool_reset, cmd_reboot, first_desk, cmd_flash
#   -- the C6 radio's firmware        c6_image, c6_stream, cmd_c6
#   -- the command line               parser, main (tools/board_pass.py, tools/perf_pass.py, tools/update_check.py)
"""Drive an attached board by name: the on-glass loop, one command per step.

    tools/board.py ports                        which port is which board, who holds it
    tools/board.py tdeck port                   its port, for MOYBYTE_GLASS_PORT=... (opens nothing)
    tools/board.py tdeck state                  what the console is doing (--json: all of it)
    tools/board.py p4 py "ws.screen" "len(ws.carts.all)"
    tools/board.py tdeck run "Brick Siege"      start a cart; it stays running
    tools/board.py tdeck leave                  end the cart, put the desk back
    tools/board.py tdeck desk                   back to the launcher/desk from anywhere
    tools/board.py tdeck perf "Brick Siege"     median drawn fps; --diag adds phase ms
    tools/board.py tdeck push ports/x.moy       copy a cart folder to the store, rescan;
                                                a compiled cart gets its chip's module;
                                                refused on a card board whose card did
                                                not mount (--internal pushes anyway)
    tools/board.py tdeck addon                  install the browser console add-on
                                                that fits the board's built image
    tools/board.py tdeck remove x.moy           take it off the store as the console
                                                removes a cart (push's counterpart)
    tools/board.py tdeck shot /tmp/tdeck.png    the glass as a PNG (--source game: the cart)
    tools/board.py p4 sh "ls /proc" "pkg update"  lines in the C shell's serial
                                                session: its output, its status
    tools/board.py tdeck pmem [--text]          the running cart's 256 pmem cells
    tools/board.py tdeck mem                    python heap, internal SRAM, PSRAM
    tools/board.py tdeck tap X Y | swipe X0 Y0 X1 Y1 [FRAMES] | open settings
    tools/board.py tdeck tail 10 [--send CMD]   print what the board says for 10 s
    tools/board.py tdeck soak [--rounds 12]     the soak (tests/glass/test_soak.py, #389):
                                                booted, then rounds of every runtime,
                                                the Editor, a beam and Wi-Fi, each
                                                heap's room a row a round
    tools/board.py tdeck flash [--build]        cable-flash its image, wait for the desk
    tools/board.py tdeck reboot [--soft]        reset it the way it allows, wait for the desk
    tools/board.py tdeck wait                   until the desk answers
    tools/board.py guition_p4 pair              by its cable, once: this PC asks to be let in over
                                                the network; Add it on the console, in Settings,
                                                Computers
    tools/board.py guition_p4 --net VERB        that console over the network: the verbs
                                                tools/board_net.py names, under its rules
                                                (--asked, --in-use)
    tools/board.py guition_p4 --net update try IMAGE MANIFEST
                                                a signed image tried there; it goes back
                                                by itself unless `update keep` keeps it
    tools/board.py tdeck log [-n 200] [-f]      the OS log, to its end or as it comes
    tools/board.py guition_p4 c6 URL            flash the C6 radio's slave image
                                                over ESP-Hosted, reboot onto it
    tools/board.py pass tdeck p4 [-k EXPR]      build, flash, suite (its perf checks), one table
                                                (tools/board_pass.py; --all,
                                                --skip-build, --no-flash, --shot,
                                                --no-perf)
    tools/board.py update-check [BOARD...]      the published release by the cable, then
                                                the published beta over the air, as people
                                                take it (tools/update_check.py)
    tools/board.py perf-baseline tdeck --image COMMIT  the perf phases by
                                                hand, on the image a just-booted
                                                board has (built from COMMIT):
                                                recorded `fresh` and set beside
                                                the last fresh run
                                                (tools/perf_pass.py)

The board is its `[board] ota` id (p4, tdeck, guition_s3, guition_p4, elecrow_p4,
xiao_zero), the same name `--board` takes everywhere else. Everything goes
through `tools/p4_autotest.py`'s `P4Board`, which opens each port with the
line state its board.toml `[serial]` block declares.

WHICH PORT, WITHOUT OPENING ONE. The ttyACM numbers shuffle across resets and
four boards share usb id 303a:1001, so a port is resolved from facts that do
not need the port opened: an explicit --port; the USB serial number (the
chip's MAC on the SoC-USB boards, read from sysfs) matched against this
machine's learned identities; or a usb id only one board declares (the
Waveshare P4's CH343). The learned identities are a file outside the repo
(`~/.config/moybyte/boards.json`, or MOYBYTE_BOARDS_FILE), because which MAC
is which board is a fact about this desk, never the tree's. A board that
answers its identity on a port is recorded there, so one `--port` teaches it
for good; `ports --probe` asks every unclaimed, unheld port once. A board
with no dev channel to answer (the headless Zeros) is recorded with
`ports --remember SERIAL=BOARD`.

A PORT ANOTHER PROCESS HOLDS IS REFUSED, naming the holder. Two readers on one
tty split its bytes, and a second open steals replies from whatever suite or
agent opened it first.

LEAVING THE DESK. `perf` ends its cart and restores diag and uncap; `push`
changes the store and rescans it, `remove` takes a folder back off it;
`shot`, `pmem`, `state` and `mem` change nothing. `run`, `tap`, `swipe` and
`open` change the console on purpose, and `desk` undoes them.
"""

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import time
from array import array

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

# Run bare (`tools/board.py ...`), the shebang finds the system python, which
# has no esptool or pyserial; every flash and suite this tool starts runs in
# sys.executable, so it re-runs itself under the checkout's venv.
_VENV = os.path.join(ROOT, ".venv")
if (__name__ == "__main__" and os.path.exists(os.path.join(_VENV, "bin", "python"))
        and os.path.realpath(sys.prefix) != os.path.realpath(_VENV)):
    os.execv(os.path.join(_VENV, "bin", "python"),
             [os.path.join(_VENV, "bin", "python"), os.path.abspath(__file__)]
             + sys.argv[1:])

import board_flash                                                 # noqa: E402
import board_net                                                   # noqa: E402
import board_session                                               # noqa: E402
import p4_autotest as pa                                           # noqa: E402
from p4_autotest import P4Board                                    # noqa: E402

BY_ID = "/dev/serial/by-id"
# Boards with a dev channel to talk to. The Zero is headless and speaks a bare
# REPL, and the web runner has no serial at all.
CONSOLE_TIERS = ("handheld", "desktop")
# A console that has not answered `state` by then is not booting any more.
WAIT_S = 120.0


class BoardError(RuntimeError):
    """A step that cannot go on, in words a person can act on."""


# -- the boards and their declarations ---------------------------------------


def boards(root=ROOT):
    """{ota id: board dir} for every flashable board in the tree."""
    return pa.board_dirs(root)


def board_file(board_dir):
    import board_config
    return board_config.load(board_dir)


def is_console(board_dir):
    return board_file(board_dir).get("board", {}).get("tier") in CONSOLE_TIERS


# -- which port: facts that need no open --------------------------------------


identities_path = pa.identities_path
load_identities = pa.load_identities


def learn(serial, board):
    """Record that USB serial `serial` is `board`. Atomic, so two tools
    learning at once leave one of their answers rather than half of each."""
    if not serial:
        return
    known = load_identities()
    if known.get(serial) == board:
        return
    known[serial] = board
    path = identities_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.%d" % (path, os.getpid())
    with open(tmp, "w") as f:
        json.dump(known, f, indent=1, sort_keys=True)
    os.replace(tmp, path)


def by_id_names(by_id=BY_ID):
    """{/dev/ttyXXX: its /dev/serial/by-id path}."""
    try:
        names = os.listdir(by_id)
    except OSError:
        return {}
    return {os.path.realpath(os.path.join(by_id, n)): os.path.join(by_id, n)
            for n in names}


def holders(port, proc="/proc"):
    """[(pid, command line)] of every other process with `port` open."""
    real = os.path.realpath(port)
    out = []
    try:
        pids = [p for p in os.listdir(proc) if p.isdigit()]
    except OSError:
        return out
    for pid in pids:
        if int(pid) == os.getpid():
            continue
        fd_dir = os.path.join(proc, pid, "fd")
        try:
            fds = os.listdir(fd_dir)
        except OSError:
            continue
        for fd in fds:
            try:
                if os.readlink(os.path.join(fd_dir, fd)) != real:
                    continue
            except OSError:
                continue
            try:
                with open(os.path.join(proc, pid, "cmdline"), "rb") as f:
                    cmd = f.read().replace(b"\0", b" ").decode(
                        "utf-8", "replace").strip()
            except OSError:
                cmd = "?"
            out.append((int(pid), cmd))
            break
    return out


def port_table(ports=None, usb_of=None, serial_of=None):
    """[(port, usb id, usb serial)] for every serial port on the machine."""
    usb_of = usb_of or pa.usb_id_of
    serial_of = serial_of or pa.usb_serial_of
    ports = pa.serial_ports() if ports is None else ports
    return [(p, usb_of(p), serial_of(p)) for p in ports]


def claim(table, dirs, known):
    """{port: (board, how)} for every port a fact settles without an open."""
    declared = {name: pa.declared_serial(d) for name, d in dirs.items()}
    out = {}
    for port, usb, serial in table:
        if serial and serial in known:
            out[port] = (known[serial], "learned serial")
    for name, ser in declared.items():
        usb = ser.get("usb")
        if not usb or name in {b for b, _ in out.values()}:
            continue
        twins = [n for n, s in declared.items() if s.get("usb") == usb]
        hits = [p for p, u, _s in table if u == usb and p not in out]
        if len(twins) == 1 and len(hits) == 1:
            out[hits[0]] = (name, "only %s" % usb)
    return out


def resolve(name, dirs, table=None, known=None):
    """The port `name` is on, and how that is known. Raises BoardError with
    the candidates and what to do when nothing settles it."""
    table = port_table() if table is None else table
    known = load_identities() if known is None else known
    claimed = claim(table, dirs, known)
    mine = [p for p, (b, _how) in claimed.items() if b == name]
    if len(mine) == 1:
        return mine[0], claimed[mine[0]][1]
    if len(mine) > 1:
        raise BoardError("%s is claimed by %s -- pass --port"
                         % (name, ", ".join(sorted(mine))))
    usb = pa.declared_serial(dirs[name]).get("usb")
    loose = [p for p, u, _s in table if u == usb and p not in claimed]
    if not loose:
        raise BoardError("no port looks like %s (usb %s) -- is it plugged in? "
                         "`tools/board.py ports` lists what is" % (name, usb))
    raise BoardError(
        "%s is one of %s (usb %s), and no serial number on this machine is "
        "known to be it. Name the port once -- `tools/board.py %s --port "
        "<port> state`, or `tools/board.py %s flash --build --port <port>` "
        "for a board with no Moybyte on it yet -- and it is remembered; or "
        "`tools/board.py ports --probe` asks each unclaimed port."
        % (name, ", ".join(loose), usb, name, name))


# -- opening a board ----------------------------------------------------------


def refuse_if_held(port):
    held = holders(port)
    if held:
        raise BoardError(
            "%s is open in another process -- a second reader steals its "
            "replies:\n%s\n(--force opens it anyway)"
            % (port, "\n".join("  pid %d: %s" % (pid, cmd[:160])
                               for pid, cmd in held)))


def addon_room(name, dirs, port, local):
    """Ready `name`'s store for the add-on folder `local`: every other
    add-on taken off, and None where the store keeps web_addon.CONSOLE_RESERVE
    free beside `local`, else why it does not (the bytes it needs and the
    bytes free), and the push is skipped, as the console's own step skips it
    (runtime/carts/web_addon.py, A STORE TOO SMALL FOR THE ADD-ON).

    The others go first: the console's confirm takes an add-on that no longer
    fits off once a boot (`tidy`), after the one that fits is there, and a
    cable push beside the old one held both, about 5.6 MB; a card-less
    store's LittleFS grew into the code area to take them, a boundary that
    never moves back (a CoreS3's area went 4224 -> 512 KiB;
    native/moy_store/code_area.md). With Use SD card off a CoreS3's internal
    store holds the add-on and then no room for a suite's carts."""
    import push_cart
    from runtime.carts import moy_seed, web_addon
    keep = os.path.basename(local)
    b = attach(name, dirs, port)
    try:
        stale = [f for f, _m in (push_cart.store_folders(b) or ())
                 if f.startswith(moy_seed.ADDON_PREFIX) and f != keep]
        if stale:
            print("removing %s" % ", ".join(stale))
            push_cart.remove_folders(b, stale, named=True)
            b.pyval("len(ws.carts.synced() or ())", timeout=60)
        root = str(b.pyval("str(ws.carts_root)", timeout=20, strict=True))
        st = b.pyval("__import__('os').statvfs(%r)" % root, timeout=20)
        have = b.pyval("(lambda o, d: sum(o.stat(d + '/' + n)[6] for n in o.listdir(d)))"
                       "(__import__('os'), %r) if %r in __import__('os').listdir(%r) else 0"
                       % (root.rstrip("/") + "/" + keep, keep, root), timeout=20) or 0
    finally:
        b.close()
    if not isinstance(st, (list, tuple)):
        return None
    block = st[0]
    size = sum(-(-os.path.getsize(os.path.join(local, f)) // block) * block
               for f in os.listdir(local))
    free = st[0] * st[3] + have
    need = size + web_addon.CONSOLE_RESERVE
    if need <= free:
        return None
    return ("the store at %s has %.1f MB free and the add-on needs %.1f MB with the "
            "%.0f MB kept for the console's carts (web_addon.CONSOLE_RESERVE)"
            % (root, free / 1048576.0, need / 1048576.0,
               web_addon.CONSOLE_RESERVE / 1048576.0))


def attach(name, dirs, port=None, force=False, log=None):
    """A P4Board on `name`'s port, identity checked unless its serial number
    already said which board it is; a verified identity is learned."""
    how = "--port"
    if port is None:
        port, how = resolve(name, dirs)
    if not force:
        refuse_if_held(port)
    b = P4Board(port, board_dir=dirs[name], log=log)
    b.drain(0.4)
    if how.endswith("serial"):
        return b
    # What the board says it is, learned whichever board it turns out to be.
    got = b.identify()
    if got in dirs:
        learn(pa.usb_serial_of(port), got)
    if got is not None and got != name:
        b.close()
        raise BoardError("%s answers as %s, not %s -- `tools/board.py ports` "
                         "shows where each board is" % (port, got, name))
    return b


def stable(port):
    """The /dev/serial/by-id name of `port` where there is one: it follows the
    board across the renumbering a reset or a flash causes."""
    return by_id_names().get(os.path.realpath(port), port)


def state_or_none(b, timeout=8.0):
    try:
        return b.state(timeout=timeout)
    except (RuntimeError, ValueError):
        return None


NOT_RUNNING = ("%s did not answer: its desktop is not running (booting, or "
               "at the REPL after `quit`). `tools/board.py %s reboot` resets "
               "it and waits; `reboot --soft` when it sits at >>>.")


def need_desk(b, name):
    """The state snapshot, or the way back when the console is not there."""
    st = state_or_none(b)
    if st is None:
        raise BoardError(NOT_RUNNING % (name, name))
    return st


def need_console(b, name):
    """One short round trip: the `state` line is kilobytes, which the P4's
    115200-baud UART takes a quarter of a second to carry."""
    if b.pyval("1", timeout=8.0) != 1:
        raise BoardError(NOT_RUNNING % (name, name))


# -- verbs --------------------------------------------------------------------


SUMMARY = ("stack", "screen", "cart", "cart_error", "notice", "desk", "order",
           "diag", "uncap", "wifi_held", "frames")


def cmd_state(b, a):
    st = need_desk(b, a.board)
    if a.json:
        print(json.dumps(st, indent=1, sort_keys=True))
        return 0
    keys = a.keys.split(",") if a.keys else [k for k in SUMMARY if k in st]
    for k in keys:
        print("%-11s %s" % (k, json.dumps(st.get(k))))
    return 0


def cmd_py(b, a):
    need_console(b, a.board)
    if a.file:
        with open(a.file) as f:
            ok = b.pyexec(f.read(), timeout=a.timeout)
        print("ok" if ok else "ERR %s" % b.last_error)
        if not ok:
            return 1
    status = 0
    for expr in a.exprs:
        if a.exec:
            ok = b.pyexec(expr, timeout=a.timeout)
            print("%s -> %s" % (expr[:80], "ok" if ok else "ERR %s" % b.last_error))
            status |= 0 if ok else 1
            continue
        val = b.pyval(expr, timeout=a.timeout)
        if b.last_error:
            print("%s -> ERR %s" % (expr[:80], b.last_error))
            status = 1
        else:
            print("%s -> %r" % (expr[:80], val))
    return status


def cmd_touches(b, a):
    """Sample the touch controller's contacts for `seconds` while someone
    presses the glass (a stylus, a fingertip, a flat thumb, a palm), then
    print each contact's sizes in the chip's unit: the numbers a board's
    palm bounds (board.toml [profile.touch] palm_small, palm_large) are set from
    (docs/multitouch_2026-12.md section 4)."""
    import time
    need_console(b, a.board)
    if a.trace:
        return touch_trace(b, a)
    print("max contacts %r, sampling %ds: press now" % (b.pyval("touch.max"), a.seconds))
    seen = {}
    end = time.time() + a.seconds
    while time.time() < end:
        got = b.pyval("touch.contacts")
        if b.last_error:
            print("ERR %s" % b.last_error)
            return 1
        for x, y, cid, size, flags in got or ():
            row = seen.setdefault(cid, [x, y, [], flags])
            row[3] |= flags
            if size is not None:
                row[2].append(size)
    for cid in sorted(seen):
        x, y, sizes, flags = seen[cid]
        if sizes:
            sizes.sort()
            print("contact %d at (%d,%d): %d samples, size min %d median %d max %d, flags %#x"
                  % (cid, x, y, len(sizes), sizes[0], sizes[len(sizes) // 2], sizes[-1], flags))
        else:
            print("contact %d at (%d,%d): no size from this chip, flags %#x" % (cid, x, y, flags))
    return 0


# The trace rides the console's frame: a hook on the shell's two-finger
# recogniser (which reads the contacts first every frame) keeps each change
# of the set with its time, so the desk runs on while it records and the
# trace is the set the shell reads. TRACE_CAP bounds it.
TRACE_CAP = 6000
TRACE_ON = """
import time
from two_fingers import TwoFingers
_trace = []
_t0 = time.ticks_ms()
_last = [None]
def _traced():
    c = tuple(touch.contacts)
    if c != _last[0] and len(_trace) < %d:
        _trace.append((time.ticks_diff(time.ticks_ms(), _t0), c))
        _last[0] = c
    TwoFingers.frame(ws.fingers)
ws.fingers.frame = _traced
"""


def touch_trace(b, a):
    """The touch set's every change, timed by the console's frame, as JSON
    lines in `a.trace`: when contacts land, lift and land again, which a
    touch rule is checked against. The desk runs on while it records."""
    import time
    if not b.pyexec("_ = 1\n_ = 2") or b.pyval("ws._g.__setitem__('touch', touch) or 1") != 1:
        print("ERR %s" % b.last_error)
        return 1
    if not b.pyexec(TRACE_ON % TRACE_CAP):
        print("ERR %s" % b.last_error)
        return 1
    print("max contacts %r, tracing %ds: press now" % (b.pyval("touch.max"), a.seconds))
    try:
        time.sleep(a.seconds)
    finally:
        b.pyval("delattr(ws.fingers, 'frame') or 1")
    n = b.pyval("len(ws._g['_trace'])") or 0
    rows = []
    for i in range(0, n, 40):
        rows.extend(b.pyval("ws._g['_trace'][%d:%d]" % (i, i + 40), timeout=20.0) or ())
    b.pyval("ws._g.pop('_trace') and 1")
    with open(a.trace, "w") as f:
        for ms, contacts in rows:
            f.write(json.dumps({"ms": ms, "c": [list(c) for c in contacts]}) + "\n")
    ids = {c[2] for _, cs in rows for c in cs}
    print("%d changes, %d contacts%s -> %s"
          % (len(rows), len(ids), ", CAPPED" if n >= TRACE_CAP else "", a.trace))
    return 0


def cmd_remove(b, a):
    """Each folder off the store as the console removes a cart
    (push_cart.remove_folders); exit 1 when one is still there."""
    need_console(b, a.board)
    import push_cart
    had = push_cart.store_folders(b)
    if had is None:
        raise BoardError("%s did not list its store" % a.board)
    had = {f for f, _m in had}
    left = push_cart.remove_folders(b, [f for f in a.folders if f in had], named=not a.pushed)
    if left is None:
        raise BoardError("%s did not list its store after the removal" % a.board)
    for f in a.folders:
        print("%s %s" % (f, "not in the store" if f not in had
                         else "still there" if f in left else "removed"))
    return 1 if left else 0


SH_ENDS = ("SH end ", "SH exit ", "SH more", "SH app ", "SH busy", "SH error")


def cmd_sh(b, a):
    """Each line in the C shell's serial session (the kernel's `sh` word,
    native/moy_sh/moy_sh_board.h): its output as it comes, then its end.
    The session is the board's one serial session, so `cd` and variables
    carry from one line to the next. Ctrl-C here sends the channel's `sh ^C`
    line, which interrupts the command; a raw 0x03 would reach the board's
    REPL on the boards whose stdin the REPL owns. Exit status: the last line's."""
    status = 0
    also = re.compile(a.also) if a.also else None
    for line in a.lines:
        n0 = len(b.lines)
        b._write_line("sh " + line)
        end, t_end = None, time.time() + a.timeout
        try:
            while end is None and time.time() < t_end:
                b._pump()
                while n0 < len(b.lines) and end is None:
                    got = b.lines[n0]
                    n0 += 1
                    if got.startswith(SH_ENDS):
                        end = got
                    elif got.startswith("SH "):
                        print(got[3:])
                    elif also is not None and also.search(got):
                        print(got)
        except KeyboardInterrupt:
            b._write_line("sh ^C")
            end = b.wait_line("SH end ", 10.0) or end
        if end is None:
            print("no end of %r in %.0f s" % (line, a.timeout), file=sys.stderr)
            return 2
        if a.verbose or not end.startswith("SH end "):
            print(end, file=sys.stderr)
        word, _, rest = end[3:].partition(" ")
        status = int(rest) if word in ("end", "exit") and rest.strip().isdigit() else \
            0 if word in ("more", "app") else 2 if word == "error" else 1
    return status


def cmd_log(b, a):
    """The OS log by the shell's `log`: whole or its last lines, `-f` as it
    comes until Ctrl-C."""
    a.lines, a.also = [log_line(a)], None
    a.timeout = 365 * 86400.0 if a.follow else 60.0
    return cmd_sh(b, a)


def log_line(a):
    return "log -f" if a.follow else "log | tail -n %d" % a.n


def cmd_pair(b, a):
    """This PC asks the console on the cable to let it in over the network
    (tools/board_net.py, PAIRING), and keeps its host key and its name. The
    yes is a tap at the console."""
    need_console(b, a.board)
    pcs = "__import__('ssh_computers')."
    host_key = b.pyval(pcs + "host_key(ws)", timeout=20)
    if not host_key:
        raise BoardError("%s has no SSH host key yet. On the console: Settings, Console password, set one; "
                         "then Settings, Running in the background, turn SSH on. Then pair again" % a.board)
    host = a.host or b.pyval("__import__('ssh_service').hostname(ws)", timeout=20) + ".local"
    got = b.pyval(pcs + "ask(ws, %r)" % board_net.public_key(), timeout=20)
    if got is None:
        raise BoardError("%s did not take the key: %s" % (a.board, b.last_error))
    board_net.remember(a.board, host, host_key)
    if not a.keep_password:
        b.pyexec(pcs + "set_password_in(ws, False)", timeout=20, strict=True)
        print("SSH there takes the computers it knows and no password now: Settings, Computers with SSH access, "
              "Password sign-in")
    if got == "in":
        print("%s lets this PC in already" % a.board)
    else:
        print("this PC asked. On the console: Settings, Computers with SSH access, Add")
    print("its Developer access, on the same page, is what `--net` runs through")
    if b.pyval("__import__('ssh_service')._state['serving']", timeout=20) is False:
        print("its SSH is off now. On the console: Settings, Console password, set one if there is "
              "none; then Settings, Running in the background, turn SSH on")
    return 0


def net_verb(a):
    """The verbs that are a shell line there, over the network."""
    if a.verb == "sh":
        return board_net.shell(a.board, "\n".join(a.lines))
    if a.verb == "log":
        return board_net.shell(a.board, log_line(a))
    if a.soft:
        raise BoardError("reboot --soft is for a board at its REPL, by the cable")
    try:
        board_net.shell(a.board, "reboot")
    except board_net.NetRefused as exc:
        if "closed the connection" not in str(exc):
            raise
    end = time.time() + a.timeout
    while time.time() < end:
        time.sleep(3.0)
        try:
            b = P4Board("net:" + a.board, board_dir=boards()[a.board])
        except board_net.NetRefused:
            continue
        b.close()
        print("%s is back" % a.board)
        return 0
    raise BoardError("%s did not answer in %.0f s" % (a.board, a.timeout))


def cmd_run(b, a):
    need_desk(b, a.board)
    line = b.cmd("run %s" % a.title, wait_for="REMOTE run", timeout=20.0)
    if line is None:
        print("no answer to `run %s` in 20 s: `state` says whether it opened" % a.title)
        return 1
    if "no cart match" in line:
        print("no cart matches %r -- `py \"[c['title'] for c in ws.carts.all]\"` "
              "lists the shelf; a cart pushed without a rescan is not on it"
              % a.title)
        return 1
    b.drain(a.settle)
    st = b.state()
    print("running %s  stack=%s" % (st.get("cart"), st.get("stack")))
    if st.get("cart_error") or st.get("notice"):
        print("  error: %s" % (st.get("cart_error") or st.get("notice")))
        return 1
    return 0


def cmd_leave(b, a):
    need_desk(b, a.board)
    b.leave_cart()
    st = b.state()
    print("stack=%s desk=%s" % (st.get("stack"), st.get("desk")))
    return 0


def cmd_desk(b, a):
    """Back to where a board boots: no cart, the launcher on top, and on the
    windowed tier the desk open."""
    st = need_desk(b, a.board)
    if st.get("cart"):
        b.leave_cart()
        st = b.state()
    stack = st.get("stack") or []
    if stack and stack[-1] not in ("launcher", "desk"):
        b.pyval("ws.home.go_home() or 1", timeout=20)
        b.drain(0.5)
        st = b.state()
    if st.get("desk") is False:
        b.pyexec("ws.home.open_desk()")
        b.drain(0.5)
        st = b.state()
    print("stack=%s desk=%s order=%s"
          % (st.get("stack"), st.get("desk"), st.get("order")))
    return 0


def cmd_perf(b, a):
    import p4_perf
    st = need_desk(b, a.board)
    diag_was = bool(st.get("diag"))
    # `state`'s uncap is the RUNNING cart's; the switch the next run takes is
    # `ws.uncap`, which is what `uncap` sets.
    uncap_was = bool(b.pyval("getattr(ws, 'uncap', False)", timeout=10))
    chip_was = bool(b.pyval("bool(ws.show_fps)", timeout=10, strict=True))
    held = st.get("wifi_held") or []
    status = 0
    try:
        # Off for the shipping fps, which p4_perf reads off the drawn-frame
        # counter; on for --diag, whose phases only the PERF line carries.
        # The FPS chip is off either way.
        p4_perf.set_diag(b, a.diag)
        if a.uncap:
            b.cmd("uncap 1", wait_for="REMOTE uncap")
        for title in a.titles:
            try:
                r = p4_perf.measure(b, title, a.secs, lambda *x: None,
                                    diag=a.diag)
            except RuntimeError as exc:
                print("%s: ERROR %s" % (title, exc))
                status = 1
                continue
            if r is None:
                print("%s: not on this board's shelf" % title)
                status = 1
                continue
            print("%s on %s: %.1f fps drawn (median of %d, worst %.0f)%s%s"
                  % (r["title"], a.board, r["fps"], r["n"], r["min"],
                     ("  draw/flush/logic/render/chrome %s ms"
                      % p4_perf.phase_text(r["phases"])) if a.diag else "",
                     ("  LINKED net=%.0f" % r["linked"])
                     if r["linked"] is not None else ""))
    finally:
        b.leave_cart()
        if a.uncap and not uncap_was:
            b.cmd("uncap 0", wait_for="REMOTE uncap")
        if bool(a.diag) != diag_was:
            b.cmd("diag %d" % diag_was, wait_for="REMOTE diag")
        b.pyexec("ws.show_fps = %r" % chip_was)
    print("  (diag %s, uncap %s, FPS chip off, wifi %s)"
          % ("on" if a.diag else "off", "on" if a.uncap else "off",
             "held by %s" % ",".join(held) if held else "off"))
    return status


# The running cart's cells: a Lua or compiled run's from its C
# (`pmem_cells`), else the Pmem the console holds (a Python or native run's,
# a native one's image read into it first), else None.
PMEM = ("(lambda l, pr: l.pmem_cells() if hasattr(l, 'pmem_cells') else "
        "(lambda f, pm: pm.values() if pm is not None else None)("
        "getattr(l, 'flush_pmem', lambda: 0)(), pr.pmem_held()))"
        "(getattr(getattr(ws.run, 'player', None), 'lua', None), ws.run.project)")


def pmem_text(cells):
    """The cells as the bytes a compiled cart packs into them: little-endian,
    four to a cell, up to the first NUL."""
    raw = b"".join((c & 0xFFFFFFFF).to_bytes(4, "little") for c in cells)
    return raw.split(b"\0", 1)[0].decode("utf-8", "replace")


def cmd_pmem(b, a):
    need_console(b, a.board)
    cells = b.pyval(PMEM, timeout=20)
    if cells is None:
        print("no pmem: %s" % (b.last_error or "no cart has one open"))
        return 1
    if a.text:
        print(pmem_text(cells[a.start:]))
        return 0
    last = max([i for i, c in enumerate(cells) if c] or [-1])
    for i in range(0, last + 1, 8):
        print("%3d: %s" % (i, " ".join("%11d" % c for c in cells[i:i + 8])))
    if last < 0:
        print("all 256 cells are 0")
    return 0


MEM = ("(lambda gc, e: (gc.collect(), (gc.mem_free(), gc.mem_alloc(), "
       "[(h[1], h[2]) for h in e.idf_heap_info(0x800)], "
       "[(h[1], h[2]) for h in e.idf_heap_info(0x400)]))[1])"
       "(__import__('gc'), __import__('esp32'))")


def cmd_mem(b, a):
    need_console(b, a.board)
    got = b.pyval(MEM, timeout=20)
    if got is None:
        print("ERR %s" % b.last_error)
        return 1
    free, alloc, sram, psram = got

    def heaps(hs):
        return "free %dK, largest %dK" % (sum(h[0] for h in hs) // 1024,
                                          max([h[1] for h in hs] or [0]) // 1024)
    print("python heap   free %dK, used %dK" % (free // 1024, alloc // 1024))
    print("internal SRAM %s" % heaps(sram))
    print("PSRAM         %s" % heaps(psram))
    return 0


SRAM = ("(lambda g: (g['total'], g['free'], g['unnamed'], g['kalloc'], g['sites'], "
        "g['parts'], g['largest'], g['low']))(__import__('dev_channel').sram_here())")


def cmd_sram(b, a):
    """Internal SRAM by part, and the kernel allocator's blocks by the
    function that asked, named from the board's built image (the one this
    tree built for it: the names are true only of the image it runs)."""
    need_console(b, a.board)
    got = b.pyval(SRAM, timeout=30)
    if got is None:
        print("ERR %s" % b.last_error)
        return 1
    total, free, unnamed, kalloc, sites, parts, largest, low = got
    print("internal SRAM %dK, free %dK, largest %dK, low %dK, unnamed %dK"
          % (total // 1024, free // 1024, largest // 1024, low // 1024, unnamed // 1024))
    print("  " + ", ".join("%s %s" % (k, "-" if v is None else "%dK" % (v // 1024))
                           for k, v in sorted(parts.items())))
    if kalloc is None:
        print("kernel allocator: keeps no table on this board")
        return 0
    print("kernel allocator %d B in internal SRAM" % kalloc)
    _print_sites(a, sites)
    return 0


def _print_sites(a, sites):
    """Rows (ra, bytes, blocks), largest first, each site named from the
    board's built image (the one this tree built for it: the names are true
    only of the image it runs)."""
    import prof_sample
    names, why = prof_sample.site_names(boards()[a.board], [r[0] for r in sites])
    if why:
        print("  (no symbols: %s)" % why)
    for ra, n, blocks in sorted((r[:3] for r in sites), key=lambda r: -r[1]):
        print("  %7d B %3d  %s" % (n, blocks, names.get(ra) or "%x" % ra))


def cmd_psram(b, a):
    """Every PSRAM block the ledger booked by the function that asked
    (`moy_kernel.kalloc_sites(True)`, native/moy_kernel/moy_mem.h), named
    from the board's built image."""
    need_console(b, a.board)
    sites = b.pyval("__import__('moy_kernel').kalloc_sites(True)", timeout=30)
    if sites is None:
        print("kernel allocator: keeps no table on this board" if not b.last_error
              else "ERR %s" % b.last_error)
        return 1 if b.last_error else 0
    print("the ledger's booked PSRAM blocks: %d B" % sum(r[1] for r in sites))
    _print_sites(a, sites)
    return 0


# THE GC WALK's console half (native/moy_kernel/modmoy_kernel.c): each live
# run that splits the gc heap's free space, its blocks, and for each block the
# chain of blocks that hold it up to a module or a VM root, named by path where
# Python can name it (a module's globals, an instance's attributes, a dict's
# keys, a list's or tuple's places). It walks after a collect and reads only;
# the lines it answers are made after the walk. An address crosses as its
# sixteenth (`at`, a small int), so no answer holds one; id() is a small int
# with the address's top bit dropped, which no RAM address sets. A big int
# left anywhere the collector scans (the VM's stack among it) holds an
# address in its digits, so the walk makes none.
GCWALK = """
def _gw(min_free, per, depth):
    import sys, moy_kernel as K
    areas, isl = K.gc_islands(min_free)
    def adr(o):
        # shifted first, so no step is a big int
        return (id(o) >> 4) & 0x7ffffff
    named = {}
    for n, m in sys.modules.items():
        named[adr(m)] = (n, m)
        d = getattr(m, '__dict__', None)
        if d is not None:
            named[adr(d)] = (n, m)
    def kids(o):
        d = o if type(o) is dict else getattr(o, '__dict__', None)
        if isinstance(d, dict):
            dot = type(o) is not dict
            for k, v in d.items():
                yield ('.%s' % k if dot and isinstance(k, str) else '[%r]' % (k,)), v
        if isinstance(o, (list, tuple)):
            for i, v in enumerate(o):
                yield '[%d]' % i, v
    def digits(r):
        # a big int's digits: data that only reads as an address
        if r[2] == 'int':
            return True
        if r[2] is not None:
            return False
        hs = K.gc_refs(r[0], 2) or ()
        return bool(hs) and all(h[2] == 'int' for h in hs)
    def chain(at):
        c, seen = [], {at}
        cur = at
        for _ in range(depth):
            rs = K.gc_refs(cur, 8) or ()
            up = None
            for r in rs:
                if r[0] == 0:
                    c.append(r)
                    return c
                if r[0] not in seen and not digits(r):
                    up = r
                    break
            if up is None:
                return c
            c.append(up)
            seen.add(up[0])
            if up[0] in named:
                return c
            cur = up[0]
        return c
    def path(at, t, c):
        top = None
        for i in range(len(c) - 1, -1, -1):
            if c[i][0] in named:
                top = i
                break
        if top is None:
            return ' < '.join(r[2] or ('root' if r[0] == 0 else 'block') for r in c)
        p, o = named[c[top][0]]
        steps = [r for r in reversed(c[:top]) if r[2] is not None] + [(at, 0, t or 'block')]
        for s, r in enumerate(steps):
            for k, v in kids(o):
                if adr(v) == r[0]:
                    p, o = p + k, v
                    break
            else:
                return p + ' > ' + ' > '.join(x[2] for x in steps[s:])
        return p
    def name(o_at, o_n, o_t):
        # the path first: the address the line prints is a big int, whose
        # digits the climb would find as one more holder
        p = path(o_at, o_t, chain(o_at))
        return '  %x %6d B %-12s %s' % (o_at << 4, o_n, o_t or '-', p)
    out = []
    for i, a in enumerate(areas):
        out.append('area %d at %x: %d KiB, largest free %d KiB' % (i, a[0] << 4, a[1] // 1024, a[2] // 1024))
        if a[2] >= min_free:
            for side, b in (('below', a[3]), ('above', a[4])):
                for o in K.gc_objs(b, 16)[:1] if b else ():
                    out.append('  ' + side + name(*o))
    for ar, at, n, lo, hi in sorted(isl, key=lambda r: -(r[3] + r[4])):
        out.append('island area %d at %x: %d B between %d KiB and %d KiB free' % (ar, at << 4, n, lo // 1024, hi // 1024))
        objs = K.gc_objs(at, n)
        for o in objs[:per]:
            out.append(name(*o))
        if len(objs) > per:
            out.append('  ... %d more blocks' % (len(objs) - per))
    return out
ws._g['_gw'] = _gw
"""


def cmd_gcwalk(b, a):
    """The gc heap's splitters by path (GCWALK)."""
    need_console(b, a.board)
    if not b.pyexec(GCWALK, timeout=30):
        print("ERR %s" % b.last_error)
        return 1
    if not b.pyexec("ws._g['_gwo'] = ws._g['_gw'](%d, %d, %d)"
                    % (a.min_kib * 1024, a.per, a.depth), timeout=a.timeout):
        print("ERR %s" % b.last_error)
        return 1
    n = b.pyval("len(ws._g['_gwo'])", timeout=10)
    for i in range(0, n or 0, 8):
        for line in b.pyval("ws._g['_gwo'][%d:%d]" % (i, i + 8), timeout=10) or ():
            print(line)
    b.pyexec("ws._g.pop('_gwo', None); ws._g.pop('_gw', None)", timeout=10)
    return 0


def cmd_tap(b, a):
    need_console(b, a.board)
    b.tap(a.x, a.y)
    print("tapped %d,%d  stack=%s" % (a.x, a.y, b.state().get("stack")))
    return 0


def cmd_swipe(b, a):
    need_console(b, a.board)
    b.swipe(a.x0, a.y0, a.x1, a.y1, frames=a.frames)
    print("swiped  stack=%s" % b.state().get("stack"))
    return 0


def cmd_open(b, a):
    need_console(b, a.board)
    print(b.open(a.what))
    return 0


def cmd_tail(b, a):
    n0 = len(b.lines)
    if a.send:
        b._write_line(a.send)
    end = time.time() + a.secs
    shown = n0
    while time.time() < end:
        b.drain(0.2)
        for line in b.lines[shown:]:
            if not a.grep or a.grep in line:
                print(line)
        shown = len(b.lines)
    return 0


# -- the picture on the glass -------------------------------------------------

# Uploaded once per shot (P4Board.pyexec, the persistent `ws._g` namespace).
# `_shot_open` takes the frame in ONE command, between two frames, so the
# picture is consistent; `_shot_next` hands it over a band at a time, deflated
# with a 256-byte window -- MicroPython's compressor searches its whole window
# for every byte, so a 4 KB window costs sixteen times as long for little
# more on a flat UI.
#
# "screen" is the buffer the panel last took: the ping-pong/triple buffers on
# every board (`comp._fbs`, the one before `_back`, or `_front` where the
# compositor keeps it). On the Guition P4 that buffer is the portrait scan
# buffer, and the host turns it back by the compositor's angle. An S3's glass
# also shows what no buffer holds (a folded game, a keyboard sent from its own
# pixels, the pad's outlines): its compositor's `copy_last_into` puts the
# picture together, in the copy that leaves alone. "game" is the
# game canvas the cart draws into, cropped to its view. `rect` (x, y, w, h of
# the landscape picture) takes that part of it alone.
SHOT_HELPERS = """
def _shot_open(comp, src, z, band, rect=None):
    import device_canvas as dc
    le = dc.PAL565_WIRE[1] == dc.PAL565[1]
    angle = 0
    ox = 0
    oy = 0
    lay = None
    whole = src != 'game' and not (hasattr(comp, '_pend3') or hasattr(comp, '_front')
                                   or getattr(comp, '_pw', None))
    if whole:
        x, y, w, h = rect or (0, 0, comp._w, comp._h)
        try:
            pic = bytearray(w * h * 2)
        except MemoryError:
            import moy_mem
            lay = ws.glass_canvas.new_cache(w, h, moy_mem.SNAPSHOT)
            if not lay.live:
                raise
            pic = memoryview(lay._buf)[:w * h * 2]
        comp.copy_last_into(pic, w, x, y, w, h, 0, 0, True)
        rect = None
    elif src == 'game':
        c = ws.run.canvas
        buf = c._buf
        stride = getattr(c, '_stride', None) or c.w
        ox = getattr(c, '_ox', 0)
        oy = getattr(c, '_oy', 0)
        w = c.w
        h = c.h
    else:
        fbs = comp._fbs
        k = len(fbs)
        i = getattr(comp, '_front', None)
        if i is None:
            q = len(getattr(comp, '_pend3', None) or ())
            i = (comp._back - 1 - q) % k if k > 1 else 0
        buf = fbs[i]
        pw = getattr(comp, '_pw', None)
        w = pw or comp._w
        h = getattr(comp, '_ph', None) or comp._h
        stride = w
        if pw:
            angle = comp.angle
    if rect:
        x, y, rw, rh = rect
        if angle == 90:
            ox, oy, w, h = y, h - x - rw, rh, rw
        elif angle == 270:
            ox, oy, w, h = w - y - rh, x, rh, rw
        else:
            ox, oy, w, h = ox + x, oy + y, rw, rh
    mv = None if whole else memoryview(buf)
    n = w * h * 2
    if whole:
        pass
    elif stride == w and ox == 0 and oy == 0:
        try:
            pic = bytes(mv[:n])
        except MemoryError:
            pic = mv[:n]
    else:
        pic = bytearray(n)
        row = w * 2
        for r in range(h):
            a = ((oy + r) * stride + ox) * 2
            pic[r * row:(r + 1) * row] = mv[a:a + row]
    st = {'pic': pic, 'pos': 0, 'n': n, 'band': band, 'out': None,
          'z': None, 'sent': 0, 'lay': lay}
    if z:
        import io
        import deflate
        st['out'] = io.BytesIO()
        st['z'] = deflate.DeflateIO(st['out'], deflate.ZLIB, 8)
    ws._g['_shot'] = st
    return (w, h, le, angle, n)


def _shot_next():
    import binascii
    st = ws._g['_shot']
    a = st['pos']
    e = min(st['n'], a + st['band'])
    piece = st['pic'][a:e]
    st['pos'] = e
    z = st['z']
    if z is None:
        out = piece
    else:
        z.write(piece)
        if e >= st['n']:
            z.close()
        o = st['out']
        o.seek(st['sent'])
        out = o.read()
        st['sent'] += len(out)
    done = e >= st['n']
    out = binascii.b2a_base64(out)
    if done:
        ws._g['_shot'] = None
        if st['lay'] is not None:
            st['lay'].release()
    return (done, out)
"""

SHOT_BAND = 32768


def rgb565_lut():
    """RGB565 word -> its 3 bytes of RGB888."""
    out = []
    for v in range(65536):
        r, g, bl = (v >> 11) & 0x1F, (v >> 5) & 0x3F, v & 0x1F
        out.append(bytes(((r << 3) | (r >> 2), (g << 2) | (g >> 4),
                          (bl << 3) | (bl >> 2))))
    return out


def words(raw, little_endian):
    """The frame's pixels as RGB565 words, whatever order the board wrote."""
    px = array("H")
    px.frombytes(raw)
    if little_endian != (sys.byteorder == "little"):
        px.byteswap()
    return px


def unrotate(px, pw, ph, angle):
    """A portrait scan buffer (pw x ph) back to the landscape picture the
    console painted, inverting the rotated compositor's `moy_rot_rect` (native/moy_glass) pixel by pixel.
    Returns (words, w, h)."""
    lw, lh = ph, pw
    out = array("H", bytes(2 * lw * lh))
    for y in range(lh):
        row = y * lw
        if angle == 90:         # landscape (x, y) -> portrait (y, lw - 1 - x)
            for x in range(lw):
                out[row + x] = px[(lw - 1 - x) * pw + y]
        elif angle == 270:      # landscape (x, y) -> portrait (lh - 1 - y, x)
            for x in range(lw):
                out[row + x] = px[x * pw + (lh - 1 - y)]
        else:
            raise ValueError("angle 90 or 270")
    return out, lw, lh


def png_of(px, w, h):
    sys.path.insert(0, ROOT)
    from tools import pngwrite
    lut = rgb565_lut()
    rows = [b"".join(map(lut.__getitem__, px[y * w:(y + 1) * w]))
            for y in range(h)]
    return pngwrite.png_bytes(rows, w, h)


def grab(b, source="screen", deflate=True, band=SHOT_BAND, rect=None):
    """(words, w, h) of the picture on `b`, landscape as the console paints,
    or of its `rect` (x, y, w, h) alone: a part costs its own share of the
    line."""
    import zlib
    if not b.pyexec(SHOT_HELPERS, timeout=30):
        raise BoardError("could not install the shot helpers: %s" % b.last_error)
    got = b.pyval("ws._g['_shot_open'](comp, %r, %d, %d, %r)"
                  % (source, 1 if deflate else 0, band, rect and tuple(rect)), timeout=60)
    if got is None:
        raise BoardError("the board would not take the frame: %s" % b.last_error)
    w, h, le, angle, n = got
    parts = []
    done = False
    while not done:
        got = b.pyval("ws._g['_shot_next']()", timeout=60)
        if got is None:
            raise BoardError("the frame stopped halfway: %s" % b.last_error)
        done, chunk = got
        parts.append(base64.b64decode(chunk))
    data = b"".join(parts)
    raw = zlib.decompress(data) if deflate else data
    if len(raw) != n:
        raise BoardError("got %d bytes of a %d-byte frame" % (len(raw), n))
    px = words(raw, le)
    if angle:
        return unrotate(px, w, h, angle)
    return px, w, h


def cmd_shot(b, a):
    need_console(b, a.board)
    t0 = time.time()
    px, w, h = grab(b, a.source, deflate=not a.raw)
    with open(a.out, "wb") as f:
        f.write(png_of(px, w, h))
    print("%s  %dx%d  %s  %.1fs" % (a.out, w, h, a.source, time.time() - t0))
    return 0


# -- the ports ----------------------------------------------------------------


def cmd_ports(a, dirs):
    for pair in a.remember or ():
        serial, _, name = pair.rpartition("=")
        if name not in dirs or not serial:
            raise BoardError("--remember takes SERIAL=BOARD, BOARD one of %s"
                             % ", ".join(sorted(dirs)))
        learn(serial, name)
    table = port_table()
    known = load_identities()
    if a.probe:
        _probe(table, dirs, known)
        known = load_identities()
    claimed = claim(table, dirs, known)
    if not table:
        print("no serial ports -- is a board plugged in?")
        return 1
    for port, usb, serial in table:
        board, how = claimed.get(port, ("?", "unclaimed"))
        held = holders(port)
        print("%-13s %-11s %-10s %-19s %s"
              % (port, board, usb or "?", serial or "?", how))
        for pid, cmd in held:
            print("%13s held by pid %d: %s" % ("", pid, cmd[:110]))
    missing = sorted(set(dirs) - {b for b, _ in claimed.values()})
    if missing:
        print("not claimed: %s" % ", ".join(missing))
    return 0


def _probe(table, dirs, known):
    """Ask each unclaimed, unheld port who it is, once, and learn the answer.
    Only ports whose usb id an attach-only board declares are asked: an open
    there is side-effect free, where a CH343 open can reset its board."""
    claimed = claim(table, dirs, known)
    for port, usb, serial in table:
        if port in claimed or holders(port):
            continue
        asker = [d for d in dirs.values()
                 if pa.declared_serial(d).get("usb") == usb
                 and pa.declared_serial(d).get("attach_only")]
        if not asker:
            continue
        got = pa._probe_identity(port, asker[0], lambda s: None)
        print("probed %s -> %s" % (port, got or "no answer"))
        if got in dirs:
            learn(serial, got)


# -- reset, flash, wait -------------------------------------------------------


# A board just reset is not written to until it has printed a line, or until
# this long has passed in silence (a board whose boot is already over).
HEAR_S = 10.0
# What a chip's ROM prints when a reset left it in its serial loader.
IN_LOADER = "waiting for download"
# What a wait that found no desk prints of what it heard: the last lines, each
# cut (a `state` reply is kilobytes).
HEARD_LINES = 60
HEARD_CUT = 1000


class NoDesk(BoardError):
    """A wait that ran out. `booting`: the board printed lines and the last
    was not its ROM loader's, so it is running something: a first boot that
    is slow, or an installer at work, which a reset would cut (a reset before
    a new image confirms itself marks it ABORTED, native/moy_installer)."""

    def __init__(self, msg, booting):
        super().__init__(msg)
        self.booting = booting


class OnTheFloor(BoardError):
    """The board stands in the kernel's recovery floor: it answers, and no
    console of it will without a choice there."""


def wait_for_desk(name, dirs, port=None, timeout=WAIT_S, quiet=False,
                  reset=False, retry=False, record=False):
    """Poll until `name` answers `state`, re-resolving the port each time (a
    reset can move it, and on some boards replaces the node under a handle
    held across it). Returns the state. The kernel's recovery floor is no desk
    (OnTheFloor); with `retry` it is told once to start again, as after a
    flash, which leaves the last image's count of failed starts in place.

    A board just `reset` is not written to until it has said something. A
    USB-Serial/JTAG console that gets a line before its boot has started
    reading holds it in the endpoint, and a host that closes and reopens the
    port meanwhile lands its line-state request in the board's stdin -- 0x03
    among it, Ctrl-C to the boot (tools/patch_usj_rx_init.py fixes the board
    and has the measurement; this keeps an older image whole too). Opening
    and closing alone is harmless, so the polls go on as before, silent.

    Every line the board sends meanwhile is kept, the port open but for the
    moment of a reopen, and a wait that finds no desk prints the last of them;
    with `record` each is printed as it comes instead, with its second."""
    end = time.time() + timeout
    last = None
    heard = not reset
    said = []
    t0 = time.time()
    kept = []

    def hear(line):
        if not line.strip():
            return
        text = "boot %6.1fs| %s" % (time.time() - t0, line[:HEARD_CUT])
        if record:
            print(text, flush=True)
        else:
            kept.append(text)

    def tell():
        if not record:
            print("\n".join(kept[-HEARD_LINES:]) or "%s sent nothing" % name, flush=True)

    while time.time() < end:
        try:
            p = port if port and os.path.exists(port) else resolve(name, dirs)[0]
            b = P4Board(p, board_dir=dirs[name], log=hear)
            try:
                got = b.drain(0.5 if heard else 2.0)
                said += [ln for ln in got if ln.strip()]
                heard = heard or bool(got) or time.time() - t0 > HEAR_S
                st = state_or_none(b, timeout=4.0) if heard else None
                at_repl = any(ln.startswith(">>>") or "isn't defined" in ln
                              for ln in b.lines[-8:])
                floor = st is not None and st.get("screen") == "recovery"
                if floor and retry:
                    b.ser.write(b"retry\n")
                    b.drain(0.5)
                elif st is None:
                    said += [ln for ln in b.drain(3.0 if heard else 0.5) if ln.strip()]
            finally:
                b.close()
            if floor:
                why = "%s: %s" % (st.get("recovery"), json.dumps(st.get("crash")))
                if not retry:
                    tell()
                    raise OnTheFloor("%s stands in the recovery floor (%s): `retry` or `safe` as a line "
                                     "starts it" % (name, why))
                retry = False
                print("%s stood in the recovery floor (%s): sent `retry` once" % (name, why), flush=True)
                continue
            if st is not None:
                if not quiet:
                    print("%s answers on %s  stack=%s" % (name, p, st.get("stack")))
                return st
            last = ("it sits at the REPL -- `tools/board.py %s reboot --soft`"
                    % name if at_repl else
                    "no state reply" if heard else "it has said nothing yet")
        except OnTheFloor:
            raise
        except Exception as exc:  # noqa: BLE001 -- booting: the port may not exist yet
            last = str(exc).splitlines()[0]
            time.sleep(0.5)
    tell()
    raise NoDesk("%s did not answer within %.0fs (%s)" % (name, timeout, last),
                 booting=bool(said) and IN_LOADER not in said[-1])


def esptool_reset(name, dirs, port):
    """Reset through the ROM loader: esptool drives the SoC's USB-JTAG, which
    an attach-only board survives (the port node stays; never a line pulse
    under an open handle there). The entry is the board's own `[flash]
    before`, which on the T-Deck is `usb_reset`."""
    before = board_file(dirs[name]).get("flash", {}).get("before")
    cmd = [sys.executable, "-m", "esptool", "--port", port]
    if before:
        cmd += ["--before", before]
    cmd += ["--after", "hard_reset", "read_mac"]
    if subprocess.call(cmd, stdout=subprocess.DEVNULL) != 0:
        raise BoardError("esptool could not reach %s on %s" % (name, port))


# A Zero has no dev channel to answer `state`: its boot is over at the line its
# store host prints once it serves, on a network (device/zero_host.py) or from
# its setup access point (device/zero_setup.py).
ZERO_UP = ("ZERO serving ", "ZERO SETUP  join ")


def wait_for_zero(name, dirs, port, timeout=WAIT_S, b=None):
    """Read a just-reset Zero's log until its boot is over, on `b` when the
    reset was sent through it; returns that line."""
    end = time.time() + timeout
    seen = []
    own = b is None
    while b is None:
        try:
            b = P4Board(port, board_dir=dirs[name])
        except OSError:                 # the C3's USB may leave with its reset, and take
            if time.time() > end:       # seconds to come back
                raise
            time.sleep(0.2)
    try:
        while time.time() < end:
            for line in b.drain(0.5):
                seen.append(line)
                if any(n in line for n in ZERO_UP):
                    print("%s is up on %s: %s" % (name, port, line.strip()))
                    return line
    finally:
        if own:
            b.close()
    raise BoardError("%s did not end its boot within %.0fs (its last line: %s)"
                     % (name, timeout, seen[-1].strip() if seen else "none"))


def cmd_reboot(name, dirs, a):
    port = stable(a.port or resolve(name, dirs)[0])
    if not a.force:
        refuse_if_held(port)
    decl = pa.declared_serial(dirs[name])
    if not is_console(dirs[name]) and not a.soft:
        esptool_reset(name, dirs, port)
        wait_for_zero(name, dirs, port, a.timeout)
        return 0
    if a.soft:
        # Ctrl-C to reach >>>, then Ctrl-D: a soft reset re-runs main.py without
        # re-enumerating USB. Sent before >>> appears, the Ctrl-D is swallowed.
        b = P4Board(port, board_dir=dirs[name])
        try:
            b.ser.write(b"\r\x03")
            b.wait_line(">>>", timeout=3.0)
            b.ser.write(b"\x04")
            if not is_console(dirs[name]):
                wait_for_zero(name, dirs, port, a.timeout, b=b)
                return 0
            b.drain(1.0)
        finally:
            b.close()
    elif decl.get("attach_only"):
        esptool_reset(name, dirs, port)
    else:
        b = P4Board(port, board_dir=dirs[name])
        try:
            b.reset()
        finally:
            b.close()
    wait_for_desk(name, dirs, port, a.timeout,
                  reset=bool(decl.get("attach_only")) and not a.soft)
    return 0


SOAK_ROUNDS = 12


def cmd_soak(name, dirs, a):
    """tests/glass/test_soak.py on `name`, its rounds `a.rounds`, inside this
    verb's session; the suite's exit status."""
    if not is_console(dirs[name]):
        raise BoardError("%s has no console to soak" % name)
    port = stable(a.port or resolve(name, dirs)[0])
    if not a.force:
        refuse_if_held(port)
    env = dict(os.environ, MOYBYTE_GLASS_BOARD=name, MOYBYTE_GLASS_PORT=port,
               MOYBYTE_GLASS_SOAK=str(a.rounds))
    return subprocess.call([sys.executable, "-m", "pytest", "-s", "-q", "-p", "no:cacheprovider",
                            os.path.join(ROOT, "tests", "glass", "test_soak.py")],
                           cwd=ROOT, env=env)


def first_desk(name, dirs, port, timeout):
    """Until the desk of an image just written by the cable answers."""
    try:
        wait_for_desk(name, dirs, port, timeout / 2, reset=True, retry=True, record=True)
    except NoDesk as exc:
        if exc.booting:
            # A board still printing its boot is left to finish it: a reset
            # during a new image's first boot aborts that image.
            print("no desk yet, but it is booting -- waiting, never resetting it")
            wait_for_desk(name, dirs, port, timeout, retry=True, record=True)
        else:
            # A board can sit in the loader after write_flash's own reset;
            # one reset through esptool starts the image just written.
            print("no desk yet -- one reset through esptool, then waiting again")
            esptool_reset(name, dirs, port)
            wait_for_desk(name, dirs, port, timeout / 2, reset=True, retry=True, record=True)


def cmd_flash(name, dirs, a):
    d = dirs[name]
    if a.build:
        if not a.main and board_flash.in_main_checkout(ROOT):
            raise BoardError(board_flash.refusal(d))
        if subprocess.call(["bash", os.path.join(d, "build.sh")], cwd=ROOT) != 0:
            raise BoardError("the %s build failed" % name)
    port = stable(a.port or resolve(name, dirs)[0])
    if not a.force:
        refuse_if_held(port)
    t0 = time.monotonic()
    if subprocess.call([sys.executable, os.path.join(HERE, "board_flash.py"),
                        "flash", d, "--port", port]
                       + (["--wipe-nvs"] if a.wipe_nvs else [])
                       + board_flash.flash_args(a), cwd=ROOT) != 0:
        raise BoardError("the flash of %s failed" % name)
    # `tools/board.py pass` reads these two lines for its flash and boot columns.
    print("board flash: written in %.1fs" % (time.monotonic() - t0), flush=True)
    if not is_console(d):
        return 0
    t0 = time.monotonic()
    first_desk(name, dirs, port, a.timeout)
    print("board flash: desk in %.1fs" % (time.monotonic() - t0), flush=True)
    if a.port:
        # A board's first flash names its port, and it is learned here, from
        # what the new desk says it is, so no later command needs --port.
        attach(name, dirs, port=port, force=True).close()
    return 0


# -- the command line ---------------------------------------------------------


# -- the C6 radio's firmware --------------------------------------------------

C6_LINK_S = 60.0
# What `ws.c6_updater.activate()` reports from a slave older than ESP-Hosted
# 2.6: it has no activate RPC, and its own ota_end already pointed its
# bootloader at the image and restarts it (Guition's factory 2.3.2 does this).
C6_NO_ACTIVATE = "c6 activate refused"


def c6_image(url):
    """(size, sha256) of the image at `url`, read on this machine: the board
    checks the bytes it streams against both before the radio may boot them."""
    import hashlib
    import urllib.request
    with urllib.request.urlopen(url, timeout=60) as r:
        data = r.read()
    return len(data), hashlib.sha256(data).hexdigest()


def c6_stream(b, url, size, sha):
    """Stream the image into the C6's inactive slot over ESP-Hosted (the path
    Settings' UPGRADE C6 RADIO takes, with no manifest) and hand it over.
    "activated", or "swapped" from a slave with no activate RPC; BoardError
    with the reason otherwise. The radio lease is held for the stream only."""
    if not b.pyval("getattr(ws, 'c6_updater', None) is not None", timeout=10):
        raise BoardError("this board has no C6 updater")
    cu = "ws.c6_updater"
    b.pyexec("ws.spine.wifi_hold('update')\n"
             "__import__('device_wifi').autoconnect_wifi(ws.wifi)", timeout=30)
    try:
        end = time.time() + C6_LINK_S
        while not b.pyval("ws.wifi.status()[0]", timeout=10):
            if time.time() > end:
                raise BoardError("the WiFi did not join a saved network "
                                 "in %.0f s" % C6_LINK_S)
            time.sleep(1.0)
        if not b.pyexec("%s.updater.begin_download({'url': %r, 'size': %d, "
                        "'sha256': %r}, sink=__import__('moy_ota').SINK_C6)"
                        % (cu, url, size, sha), timeout=60):
            raise BoardError("the download did not start: %s"
                             % b.pyval("%s.updater.error" % cu, timeout=10))
        # Never a step past the size: an image without the dl_step bound
        # fails the read after a plain-HTTP close.
        step = ("(lambda c: [c.download_step() for _ in range(4) "
                "if c.dl_done < %d])(%s)" % (size, cu))
        while True:
            b.pyval(step, timeout=60)
            done = b.pyval("%s.dl_done" % cu, timeout=10)
            err = b.pyval("%s.updater.error" % cu, timeout=10)
            if err:
                raise BoardError("the download failed: %s" % err)
            print("  %d / %d" % (done, size), end="\r", flush=True)
            if done >= size:
                break
        print()
        if b.pyval("%s.download_finish()" % cu, timeout=30) is None:
            raise BoardError("the image did not verify: %s"
                             % b.pyval("%s.error" % cu, timeout=10))
        if b.pyval("%s.activate()" % cu, timeout=60):
            return "activated"
        err = b.pyval("%s.error" % cu, timeout=10)
        if err == C6_NO_ACTIVATE:
            return "swapped"
        raise BoardError("the radio did not take it: %s" % err)
    finally:
        b.pyexec("ws.spine.wifi_release('update')", timeout=30)


def cmd_c6(name, dirs, a):
    size, sha = c6_image(a.url)
    print("%s: %d bytes, sha256 %s" % (a.url, size, sha))
    b = attach(name, dirs, a.port, a.force,
               log=(lambda s: print("  | " + s)) if a.verbose else None)
    try:
        need_console(b, name)
        how = c6_stream(b, a.url, size, sha)
    finally:
        b.close()
    print("handed over (%s); rebooting the console onto the new radio" % how)
    a.soft = False
    cmd_reboot(name, dirs, a)
    b = attach(name, dirs, a.port, a.force)
    try:
        ver = b.pyval("__import__('moy_c6').fwversion()", timeout=10)
        shim = b.pyval("__import__('moy_c6').shim_version()", timeout=10)
    finally:
        b.close()
    print("the C6 runs ESP-Hosted %s, ESP-NOW shim %s" % (ver, shim))
    return 0


ON_THE_CONSOLE = {"state": cmd_state, "py": cmd_py, "run": cmd_run,
                  "leave": cmd_leave, "desk": cmd_desk, "perf": cmd_perf,
                  "pmem": cmd_pmem, "mem": cmd_mem, "sram": cmd_sram, "psram": cmd_psram, "tap": cmd_tap,
                  "swipe": cmd_swipe, "open": cmd_open, "tail": cmd_tail,
                  "shot": cmd_shot, "sh": cmd_sh, "remove": cmd_remove,
                  "touches": cmd_touches, "gcwalk": cmd_gcwalk, "log": cmd_log,
                  "pair": cmd_pair}


def _common(ap, default):
    """The options every verb takes, wherever they are typed. The copies on
    the verbs default to SUPPRESS so they cannot overwrite a value given
    before the verb."""
    ap.add_argument("--port", default=default(None),
                    help="the serial port, when the machine cannot tell (it "
                         "is learned once the board answers on it)")
    ap.add_argument("--force", action="store_true", default=default(False),
                    help="open the port even when another process holds it")
    ap.add_argument("--net", action="store_true", default=default(False),
                    help="over the home network, a console paired with this PC (`pair`)")
    ap.add_argument("--asked", action="store_true", default=default(False),
                    help="(--net) its owner said yes to this change, whatever the hour")
    ap.add_argument("--in-use", action="store_true", default=default(False),
                    help="(--net) even while somebody uses the console")
    ap.add_argument("-v", "--verbose", action="store_true",
                    default=default(False), help="echo every serial line")


def parser(dirs):
    ap = argparse.ArgumentParser(
        description=__doc__.split("\n")[0],
        epilog="`tools/board.py BOARD VERB -h` for a verb's options.")
    ap.add_argument("board", choices=sorted(dirs) + ["ports", "pass", "update-check",
                                                     "perf-baseline"],
                    help="the board's [board] ota id, `ports`, `pass "
                         "BOARD...` (`tools/board.py pass -h`), "
                         "`update-check [BOARD...]` or `perf-baseline BOARD`")
    _common(ap, lambda v: v)
    ap.add_argument("--probe", action="store_true",
                    help="(ports) ask each unclaimed port who it is, once")
    ap.add_argument("--remember", action="append", metavar="SERIAL=BOARD",
                    help="(ports) record which board a USB serial number is, "
                         "without opening anything")
    common = argparse.ArgumentParser(add_help=False)
    _common(common, lambda v: argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="verb", parser_class=argparse.ArgumentParser)
    add = sub.add_parser

    def verb(name, **kw):
        return add(name, parents=[common], **kw)

    verb("port", help="print its port (the by-id name); opens nothing")
    p = verb("state", help="the console's state")
    p.add_argument("--json", action="store_true", help="every field")
    p.add_argument("--keys", help="comma-separated fields to print")
    p = verb("py", help="evaluate expressions on the console")
    p.add_argument("exprs", nargs="*")
    p.add_argument("--exec", action="store_true",
                   help="run each as statements (the shared ws._g namespace)")
    p.add_argument("--file", help="a snippet to run first, as statements")
    p.add_argument("--timeout", type=float, default=30.0)
    p = verb("touches", help="sample the touch contacts' sizes while someone presses")
    p.add_argument("seconds", type=int, nargs="?", default=20)
    p.add_argument("--trace", metavar="FILE",
                   help="record every change of the set, timed by the frame, as JSON lines")
    p = verb("sh", help="run lines in the C shell's serial session (`sh` word)")
    p.add_argument("lines", nargs="+", metavar="LINE")
    p.add_argument("--timeout", type=float, default=60.0,
                   help="seconds to wait for each line's end")
    p.add_argument("--also", metavar="REGEX",
                   help="print the board's other lines that match too (HITCH, PERF)")
    p = verb("run", help="start a cart by title; it stays running")
    p.add_argument("title")
    p.add_argument("--settle", type=float, default=2.5,
                   help="seconds before checking it came up")
    verb("leave", help="end the running cart, put the desk back")
    verb("desk", help="back to the launcher (and desk) from anywhere")
    p = verb("perf", help="median drawn fps of a cart")
    p.add_argument("titles", nargs="+")
    p.add_argument("--secs", type=float, default=8.0)
    p.add_argument("--diag", action="store_true",
                   help="PERF DIAG on: phase ms, at the diag's own cost")
    p.add_argument("--uncap", action="store_true",
                   help="every loop frame draws (how the compiled carts' "
                        "floors are measured)")
    p = verb("push", help="copy a cart folder to the store, rescan (a compiled "
                          "cart with no module for the board's chip gets one, "
                          "unsigned)")
    p.add_argument("cart")
    p.add_argument("--only", action="append",
                   help="push just this file, as its path inside the cart "
                        "(scenes/x.moyscene); repeatable")
    p.add_argument("--dest")
    p.add_argument("--no-rescan", action="store_true")
    p.add_argument("--internal", action="store_true",
                   help="push to the internal store on a card board whose "
                        "console booted there (refused without it)")
    p = verb("remove", help="take folders of the carts folder off the store "
                            "the way the console removes a cart (pkg.removed: "
                            "the record, the folder, the files it wrote, its "
                            "consent and keys); push's counterpart")
    p.add_argument("folders", nargs="+", metavar="FOLDER",
                   help="a name in the carts folder (elf_hello.moy)")
    p.add_argument("--pushed", action="store_true",
                   help="only those a tool's or a suite's push made and marked")
    p = verb("addon", help="push the browser console add-on cart that fits "
                           "this board's built image (its dist/ pack), as "
                           "Get Carts would install it")
    p = verb("refresh-wasm", help="rebuild the stale compiled-cart modules "
                                  "this BOARD'S STORE actually has "
                                  "(tools/refresh_wasm.py) -- what a "
                                  "format-version bump asks for")
    p.add_argument("paths", nargs="*",
                   help="local folders to look for a matching source in, "
                        "beside ports/jet (default: system_carts/ and ports/)")
    p = verb("shot", help="the glass as a PNG")
    p.add_argument("out")
    p.add_argument("--source", choices=("screen", "game"), default="screen",
                   help="screen: the buffer the panel last took; game: the "
                        "cart's canvas")
    p.add_argument("--raw", action="store_true",
                   help="send the frame uncompressed")
    p = verb("pmem", help="the running cart's pmem cells")
    p.add_argument("--text", action="store_true",
                   help="decode the cells as a NUL-terminated string")
    p.add_argument("--start", type=int, default=0, help="first cell (--text)")
    verb("mem", help="python heap, internal SRAM, PSRAM")
    verb("sram", help="internal SRAM by part, and the kernel's blocks by the code that asked")
    verb("psram", help="the kernel's PSRAM blocks of 2 KB and up by the code that asked")
    p = verb("gcwalk", help="the gc heap's live runs that split its free space, "
                            "each block named by the path that holds it")
    p.add_argument("--min-kib", type=int, default=4,
                   help="free KiB a run needs on both sides to count")
    p.add_argument("--per", type=int, default=6, help="blocks named per run")
    p.add_argument("--depth", type=int, default=12, help="holders climbed per block")
    p.add_argument("--timeout", type=float, default=120.0)
    p = verb("tap", help="a tap at X Y, through the pointer feed")
    p.add_argument("x", type=int)
    p.add_argument("y", type=int)
    p = verb("swipe", help="a drag from X0 Y0 to X1 Y1 over FRAMES frames")
    for k in ("x0", "y0", "x1", "y1"):
        p.add_argument(k, type=int)
    p.add_argument("frames", type=int, nargs="?", default=20)
    p = verb("open", help="open settings|projects|appearance|wifi|log")
    p.add_argument("what")
    p = verb("tail", help="print what the board says")
    p.add_argument("secs", type=float)
    p.add_argument("--send", help="a command line to send first")
    p.add_argument("--grep", help="only lines containing this")
    p = verb("log", help="the OS log (the shell's `log`)")
    p.add_argument("-n", type=int, default=200, help="its last lines")
    p.add_argument("-f", "--follow", action="store_true", help="and what it says from now on")
    p = verb("pair", help="by the cable: ask the console to let this PC in over the network")
    p.add_argument("--host", help="its address there, where `NAME.local` does not resolve")
    p.add_argument("--keep-password", action="store_true",
                   help="its Console password goes on signing in over SSH; without this a paired "
                        "console takes its computers' keys alone")
    p = verb("update", help="(--net) a signed image tried there, then kept or gone back by itself")
    p.add_argument("what", choices=("status", "try", "keep", "back"))
    p.add_argument("files", nargs="*", metavar="IMAGE MANIFEST", help="(try) the signed pair")
    p.add_argument("--was", nargs=2, metavar=("IMAGE", "MANIFEST"),
                   help="(try) the signed pair of the version that runs, (back) of the one "
                        "before it, for a card without it")
    p.add_argument("--skip", action="append", default=[], metavar="CHECK",
                   help="(keep) leave this one check out, by its name")
    p = verb("soak", help="the soak: booted, then ROUNDS of every runtime, the "
                          "Editor, a beam and Wi-Fi, every heap's room held to "
                          "its after-boot reading (tests/glass/test_soak.py)")
    p.add_argument("--rounds", type=int, default=SOAK_ROUNDS)
    p = verb("flash", help="cable-flash the built image, then wait")
    p.add_argument("--build", action="store_true", help="build it first")
    p.add_argument("--wipe-nvs", action="store_true",
                   help="reset NVS too (Bluetooth pairings, Wi-Fi); a flash keeps it")
    board_flash.flash_flags(p)
    p.add_argument("--timeout", type=float, default=WAIT_S)
    p = verb("reboot", help="reset the way this board allows, wait")
    p.add_argument("--soft", action="store_true",
                   help="Ctrl-C then Ctrl-D: for a board sitting at >>>")
    p.add_argument("--timeout", type=float, default=WAIT_S)
    p = verb("wait", help="until the desk answers")
    p.add_argument("--timeout", type=float, default=WAIT_S)
    p = verb("c6", help="flash the C6 radio's slave image from a URL over "
                        "ESP-Hosted, then reboot (a P4)")
    p.add_argument("url", help="the slave's APP image, served where the "
                               "board's WiFi reaches it")
    p.add_argument("--timeout", type=float, default=WAIT_S)
    return ap


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["pass"]:
        import board_pass
        return board_pass.main(argv[1:])
    if argv[:1] == ["update-check"]:
        import update_check
        return update_check.main(argv[1:])
    if argv[:1] == ["perf-baseline"]:
        import perf_pass
        return perf_pass.main(argv[1:])
    dirs = boards()
    a = parser(dirs).parse_args(argv)
    try:
        if a.board == "ports":
            return cmd_ports(a, dirs)
        if a.verb is None:
            raise BoardError("which verb? `tools/board.py %s -h` lists them"
                             % a.board)
        if a.net:
            verb = a.verb if a.verb != "update" else "update " + a.what
            board_net.permit(a.board, verb, asked=a.asked, in_use=a.in_use)
            a.port, a.force = board_net.PREFIX + a.board, True
        if a.verb == "port":
            port = stable(a.port or resolve(a.board, dirs)[0])
            held = holders(port)
            print(port)
            for pid, cmd in held:
                print("held by pid %d: %s" % (pid, cmd[:110]), file=sys.stderr)
            session = board_session.holder(a.board)
            if session is not None:
                print("in a session: %s" % board_session.describe(session),
                      file=sys.stderr)
            return 1 if held or session is not None else 0
        try:
            with board_session.take(a.board):
                return run_verb(a, dirs)
        except board_session.BoardSessionHeld as exc:
            raise BoardError(str(exc)) from None
    except (BoardError, board_net.NetRefused) as exc:
        print(exc, file=sys.stderr)
        return 2


def run_verb(a, dirs):
    """One verb on `a.board`, inside the board's session."""
    if a.net and a.verb in ("sh", "log", "reboot"):
        return net_verb(a)
    if a.verb == "update":
        if not a.net:
            raise BoardError("`update` is for a console over the network, --net: by the cable, `flash`")
        import board_update
        try:
            return board_update.main(a, lambda: attach(a.board, dirs, a.port, a.force))
        except board_update.UpdateError as exc:
            raise BoardError(str(exc)) from None
    if a.verb == "push":
        port = a.port or resolve(a.board, dirs)[0]
        if not a.force:
            refuse_if_held(port)
        import push_cart
        argv2 = [a.cart, "--board", a.board, "--port", port]
        for f in a.only or ():
            argv2 += ["--only", f]
        if a.dest:
            argv2 += ["--dest", a.dest]
        if a.no_rescan:
            argv2.append("--no-rescan")
        if a.internal:
            argv2.append("--internal")
        return push_cart.main(argv2)
    if a.verb == "addon":
        port = a.port or resolve(a.board, dirs)[0]
        if not a.force:
            refuse_if_held(port)
        import push_cart
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            import board_flash
            folder = board_flash.addon_folder(dirs[a.board], tmp)
            why = addon_room(a.board, dirs, port, folder)
            if why:
                print("ADD-ON NOT PUSHED: %s; the console runs without it, as a "
                      "user's would" % why)
                return 0
            print("pushing %s" % os.path.basename(folder))
            return push_cart.main([folder, "--board", a.board, "--port", port])
    if a.verb == "refresh-wasm":
        port = a.port or resolve(a.board, dirs)[0]
        if not a.force:
            refuse_if_held(port)
        import refresh_wasm
        paths = a.paths or list(refresh_wasm.DEFAULT_PATHS)
        done, total = refresh_wasm.refresh(a.board, port, paths,
                                           verbose=a.verbose)
        return 0 if done == total else 1
    if a.verb == "soak":
        return cmd_soak(a.board, dirs, a)
    if a.verb == "flash":
        return cmd_flash(a.board, dirs, a)
    if a.verb == "reboot":
        return cmd_reboot(a.board, dirs, a)
    if a.verb == "wait":
        wait_for_desk(a.board, dirs, a.port, a.timeout)
        return 0
    if not is_console(dirs[a.board]):
        raise BoardError("%s has no dev channel: `ports`, `flash` and "
                         "`reboot` are what apply" % a.board)
    if a.verb == "c6":
        return cmd_c6(a.board, dirs, a)
    b = attach(a.board, dirs, a.port, a.force,
               log=(lambda s: print("  | " + s)) if a.verbose else None)
    try:
        return ON_THE_CONSOLE[a.verb](b, a)
    finally:
        b.close()


if __name__ == "__main__":
    sys.exit(main())
