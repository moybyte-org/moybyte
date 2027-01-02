#!/usr/bin/env python3
# Map (grep -n a name to jump there):
#   NotRun, Failed   a board nothing was written to, and a check that did not pass
#   published        a channel's signed manifest, and the stable install image held to its own
#   parts            that image's pieces: bootloader and table, installer, app
#   Link             the board's port through its restarts, every line it says kept
#   restarts         the update's restarts, those a watchdog or a crash made counted
#   take, give_back  the console's carts, settings and versions; what differs put back
#   plan, write, over_the_air  the two moves
#   judge            what the update left wrong
#   check            one board, start to end: its record
#   main             `tools/board.py update-check [BOARD...]`
"""`tools/board.py update-check [BOARD...]`: does the published release take the
published beta, the way people take it?

    tools/board.py update-check                  every console on a cable here
    tools/board.py update-check tdeck p4         these

On each board, together:

1. what the console holds is read: its carts by folder, its settings, its
   channel, the radio chip's version;
2. the published release (`firmware-latest`) is written by the cable: its
   installer and app, each held to the checksum of its manifest, and its
   bootloader and table. The store, the card, NVS and the running carts' saves
   are not written. A board whose partition table is another than the
   release's, or whose store is in a newer format, is refused before anything
   is written: the release would not read that store;
3. the console is set to the beta channel and its update window opened. The
   button A says yes to the download, and again to the install; the board does
   the rest itself. The radio chip's own update is another window, never opened;
4. at the desk again: the label and version are the beta manifest's, the log
   said "marked app valid", every cart is still there, the settings are as they
   were, the radio chip has its version, and no watchdog or crash restarted it;
5. the channel and any setting that moved are put back, and the cart that
   stood open is started again, full screen if it was; one that no longer starts has a line of its
   own, and fails nothing: a cart of a newer tree than the beta does not.

A board ends on the published beta, whatever it ran before: its line names
that, and says so where it was a bench image (tools/bench_keys.py).

One line a board, `ok`, `FAILED` or `not run`, each with why. Exit 0 when every
board passed, 1 when one failed, 2 when none failed and one was not run. The
logs and a record a board, `BOARD.update.json`, go where a pass's do
($TMPDIR/board-pass), the times into the machine's timing log. The log, the
record and the line name settings by their key, never by their value."""

import argparse
import ast
import contextlib
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (HERE, ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import board                                                        # noqa: E402
import board_caps                                                   # noqa: E402
import board_config                                                 # noqa: E402
import board_flash                                                  # noqa: E402
import board_session                                                # noqa: E402
import p4_autotest as pa                                            # noqa: E402
import release_store                                                # noqa: E402
import timings                                                      # noqa: E402

STABLE, BETA = "firmware-latest", "firmware-beta"
CHANNEL = "ota_channel"          # the one setting the check itself moves
CHECK_S = 120                    # joining the network and reading the manifest
STALL_S = 180                    # a download that has not moved
SILENT_S = 300                   # an install that has said nothing
INSTALL_S = 900                  # from the second yes to the confirmed image
SETTLE_S = 20                    # the new desk is listened to before it is judged
QUIET_S = 8                      # an attach-only board's port is opened again after this
PRESSES = 3                      # a yes the window did not take is said again
CONFIRMED = "marked app valid"
NOISE = ("PERF", "LOOP", "HITCH", "load:", "MOYINST progress",
         "PY {", "PY (")         # `take`'s answer, the settings' values in it, and the window's

_RST = re.compile(r"rst:0x[0-9a-f]+ \((\w+)\)")
_DOG = re.compile(r"Task watchdog got triggered|wdt timeout", re.I)


class NotRun(RuntimeError):
    """The board is left as it was found, nothing written; exit 2."""


class Failed(RuntimeError):
    """The update did not go the way people need it to; exit 1."""


# -- what is published ---------------------------------------------------------


def published(tag, ota, store=release_store.Release):
    """The manifest of board `ota` on the channel `tag`."""
    raw = store(tag).read("latest-%s.json" % ota)
    if raw is None:
        raise NotRun("nothing is published for it on %s" % tag)
    return json.loads(raw)


def install_name(manifest):
    """The website's install image beside the manifest's app."""
    name = manifest["filename"]
    if not name.endswith("_app.bin"):
        raise NotRun("the release's app is called %s: no install image beside it" % name)
    return name[:-len("_app.bin")] + "_install.bin"


def parts(image, offset, table, manifest):
    """`image` (the bytes of an install image that starts at flash `offset`),
    as [(name, flash offset, bytes)] to write: all below NVS (the bootloader
    and the table), then each app partition's own. An app whose bytes are not
    its manifest's is refused."""
    nvs = board_flash.nvs_of(table)
    apps = [(sub, off) for _l, typ, sub, off, _s in table if typ == 0]
    want = {0x00: ("installer", manifest.get("installer")), 0x10: ("app", manifest)}
    out = [("bootloader and table", offset, image[:nvs[0] - offset])]
    for sub, off in apps:
        name, block = want.get(sub, (None, None))
        if name is None:
            continue
        if not block:
            raise NotRun("the release's manifest names no %s for its table" % name)
        got = image[off - offset:off - offset + int(block["size"])]
        if hashlib.sha256(got).hexdigest() != block["sha256"]:
            raise NotRun("the published %s is not the one its manifest names" % name)
        out.append((name, off, got))
    if out[-1][0] != "app":
        raise NotRun("the published image holds no app")
    return out


def store_format(label):
    """The store format release `label` writes, or None where its tag is not
    here."""
    p = subprocess.run(["git", "-C", ROOT, "show", "v%s:runtime/carts/moy_seed.py" % label],
                       capture_output=True, text=True)
    m = re.search(r"^STORE_FORMAT = (\d+)", p.stdout, re.M)
    return int(m.group(1)) if m else None


def retired():
    """The built-ins' folders this tree's firmware takes off a store
    (moy_seed.RETIRED_FOLDERS), whose going is the update's work."""
    with open(board_config.runtime_file("moy_seed.py"), encoding="utf-8") as f:
        m = re.search(r"^RETIRED_FOLDERS = (\(.*?\))", f.read(), re.M | re.S)
    return set(ast.literal_eval(m.group(1)))


# -- the board's port ----------------------------------------------------------


class Link:
    """The board's console for the length of a check. Its lines are kept with
    their second; the port is opened again where a restart took the old one."""

    def __init__(self, name, dirs, say=print, clock=time):
        self.name, self.dirs, self.say, self.clock = name, dirs, say, clock
        self.t0 = clock.time()
        self.lines = []
        self.heard = self.quiet = self.t0
        self.b = None
        self.open()

    def open(self):
        self.b = board.attach(self.name, self.dirs, log=self.hear)

    def close(self):
        if self.b is not None:
            with contextlib.suppress(OSError):
                self.b.close()
            self.b = None

    def hear(self, line):
        self.heard = self.quiet = self.clock.time()
        self.lines.append(line)
        if line.strip() and not line.startswith(NOISE):
            self.say("%6.1f| %s" % (self.quiet - self.t0, line[:board.HEARD_CUT]))

    def pump(self, secs, until=(), start=None):
        """Listen for `secs`, or to the first line since `start` (default:
        now) that holds one of `until`: that line, else None."""
        at = len(self.lines) if start is None else start
        end = self.clock.time() + secs
        while True:
            while at < len(self.lines):
                line = self.lines[at]
                at += 1
                if any(u in line for u in until):
                    return line
            if self.clock.time() >= end:
                return None
            try:
                if self.b is None:
                    self.open()
                self.b.drain(0.2)
                stale = self.b.attach_only and self.clock.time() - self.quiet > QUIET_S
            except (OSError, board.BoardError):
                stale = True
                self.clock.sleep(0.5)
            if stale:
                self.quiet = self.clock.time()
                self.close()

    def ask(self, expr, timeout=20.0):
        """`expr` on the console, or None when it did not answer."""
        try:
            if self.b is None:
                self.open()
            return self.b.pyval(expr, timeout=timeout)
        except (OSError, board.BoardError):
            self.close()
            return None

    def do(self, code):
        if self.b is None:
            self.open()
        self.b.pyexec(code, timeout=60.0, strict=True)


def restarts(lines):
    """{"restarts": n, "watchdog": [cause], "crash": [cause]} of what the
    board said: each restart by the ROM's reason and what was said ahead of
    it, a watchdog that barked without a restart counted too."""
    out = {"restarts": 0, "watchdog": [], "crash": []}
    dog = crash = None

    def end(reason=""):
        if dog or "WDT" in reason:
            out["watchdog"].append(dog or reason)
        elif crash:
            out["crash"].append(crash)
    for line in lines:
        m = _RST.search(line)
        if m:
            out["restarts"] += 1
            end(m.group(1))
            dog = crash = None
        elif _DOG.search(line):
            dog = dog or line.strip()[:120]
        elif any(c in line for c in pa.CRASH_MARKS):
            crash = crash or line.strip()[:120]
    end()
    return out


# -- what the console holds ----------------------------------------------------

READ = """
def _update_check():
    import moy_docs, moy_net, moy_ota, moy_seed
    root = ws.carts_root
    ws.system.flush()           # rows that wait for another's write: a cart's plays
    ws.prefs.write_now()
    def read():
        return (moy_docs.load_system(root), moy_seed.load_store_version(root),
                len(moy_docs.load_wifi(root)))
    st, ver, nets = ws.with_sd(read)
    return {'settings': st, 'store': ver[0] if ver else None, 'networks': nets,
            'carts': sorted(str(c['path']).split('/')[-1] for c in ws.carts.all),
            'label': ws.updater.version_label(), 'version': moy_ota.FIRMWARE_VERSION,
            'channel': ws.toggles.ota_channel(), 'keys': len(moy_net.ota_keys())}
"""
FULL = "bool(ws.wm.windows[ws.wm.focus_key].full())"         # no window of a fullscreen board's: None
RADIO = "__import__('moy_c6').shim_version()"


def take(link):
    """The console's carts, settings, channel and versions, read off the store
    itself. The settings' values stay in this process."""
    for left in (2, 1, 0):
        try:
            link.do(READ)
            got = link.b.pyval("ws._g['_update_check']()", timeout=60.0, strict=True)
            break
        except pa.DeviceError:           # a line cut by one of another task's
            if not left:
                raise
    got["radio"] = link.ask(RADIO) if "c6" in board_caps.caps(link.dirs[link.name]) else None
    return got


def moved(was, now):
    """The keys two readings' settings differ in, but for the channel."""
    a, b = was["settings"], now["settings"]
    return sorted(k for k in set(a) | set(b) if k != CHANNEL and a.get(k) != b.get(k))


def give_back(link, found):
    """The channel and every setting as `found`, written and read again: the
    keys that would not go back."""
    now = take(link)
    want = found["settings"]
    for k in moved(found, now) + [CHANNEL]:
        if want.get(k) != now["settings"].get(k):
            link.do("ws.system.set(%r, %r)" % (k, want[k]) if k in want
                    else "ws.system.delete(%r)" % k)
    now = take(link)
    return moved(found, now) + ([CHANNEL] if want.get(CHANNEL) != now["settings"].get(CHANNEL)
                                else [])


# -- the two moves -------------------------------------------------------------


def _facts(name, dirs):
    cfg = board.board_file(dirs[name])
    fl = cfg["flash"]
    return cfg["board"]["chip"], fl.get("baud"), fl.get("stub"), fl


def plan(name, dirs, port, image, manifest):
    """What `write` puts on the board at `port`, out of the install image's
    file: (otadata's offset and size, parts). The board is held in its loader
    from here; one the release does not fit is started again and refused."""
    chip, baud, stub, fl = _facts(name, dirs)
    offset = int(str(fl["offset"]), 0)
    try:
        rc, there = board_flash.read_table(chip, port, baud, fl.get("before"), stub)
        if rc:
            raise NotRun("esptool could not read its partition table")
        table = board_flash.parse_table(board_flash._image_table(image, offset) or b"")
        if not table or board_flash.parse_table(there) != table:
            raise NotRun("the release has another partition table than this board, whose store it "
                         "would empty")
        with open(image, "rb") as f:
            pieces = parts(f.read(), offset, table, manifest)
        return next((off, size) for _l, typ, sub, off, size in table if (typ, sub) == (1, 0)), pieces
    except NotRun:
        board.esptool_reset(name, dirs, port)
        board.wait_for_desk(name, dirs, port, reset=True)
        raise


def write(name, dirs, port, boot, pieces):
    """The release written by the cable: otadata erased first, so the board
    starts what is written, then `pieces` in one run; then its desk."""
    chip, baud, stub, fl = _facts(name, dirs)
    with tempfile.TemporaryDirectory() as tmp:
        args = ["--before", str(fl["before"])] if fl.get("before") else []
        args += ["--after", str(fl.get("after", "hard_reset")), "write_flash"]
        for part, off, data in pieces:
            path = os.path.join(tmp, "at_%#x.bin" % off)
            with open(path, "wb") as f:
                f.write(data)
            print("%s: %d bytes at %#x" % (part, len(data), off))
            args += [hex(off), path]
        if (board_flash._esptool(chip, port, baud, "--after", "no_reset", "erase_region",
                                 hex(boot[0]), hex(boot[1]), stub=stub)
                or board_flash._esptool(chip, port, baud, *args, stub=stub)):
            raise Failed("the cable's write of the release failed")
    try:
        board.first_desk(name, dirs, port, board.WAIT_S)
    except board.BoardError as exc:
        raise Failed("the release did not start after the cable's write: %s" % exc) from None


WINDOW = ("(ws.update_ui._upd_phase, str(ws.update_ui._upd_msg or ws.updater.error or ''), "
          "ws.updater.dl_done, str(ws.update_ui.offered or ''))")
GONE = pa.RESET_MARKS + ("MOYINST",)     # the console has left for the installer
PRESS = "ws.input.source('perf').set_button('a', %s)"


def press(link):
    link.do(PRESS % True)
    link.pump(0.2)
    link.do(PRESS % False)


def over_the_air(link, beta, steps):
    """The console updated by its own window, from the check to the desk of the
    beta; `steps` gets each part's seconds."""
    clock = link.clock
    link.do("ws.toggles.ota_channel() == 'unstable' or ws.toggles.cycle_channel(1)")
    if link.ask("ws.toggles.ota_channel()") != "unstable":
        raise Failed("the console did not take the beta channel")
    link.do("ws.update_ui.open_update_online()")
    began = moved_at = clock.time()
    was, done, said, opened, silent, install = None, -1, 0, 1, 0, None
    while True:
        start = len(link.lines)
        gone = link.pump(1.0, GONE)
        if gone and install is not None:
            break
        if gone:
            raise Failed("the console restarted while its update window was at %r" % (was,))
        got = link.ask(WINDOW)
        now = clock.time()
        if got is None:
            silent += 1
            if silent > 4:
                raise Failed("the console went silent while its update window was at %r" % (was,))
            continue
        silent = 0
        phase, msg, bytes_, offered = got
        if (phase, bytes_) != (was, done):
            moved_at = now
        if phase != was:
            said = 0
            link.say("%6.1f| update window: %s %s" % (now - link.t0, phase, msg or offered))
        was, done = phase, bytes_
        if phase in ("updated", "rolledback") and opened < 3:
            opened += 1                  # an earlier update's result, shown once
            link.do("ws.update_ui.open_update_online()")
        elif phase == "confirm_online":
            if offered != beta["label"]:
                raise Failed("the console offers %r, and %r is published" % (offered, beta["label"]))
            steps.setdefault("check", now - began)
            if said >= PRESSES:
                raise Failed("the console does not take the yes to the download")
            said += 1
            press(link)
        elif phase == "confirm":
            steps.setdefault("download", now - began - steps.get("check", 0))
            if said >= PRESSES:
                raise Failed("the console does not take the yes to the install")
            said += 1
            install, start = now, len(link.lines)
            press(link)
            if link.pump(6.0, GONE, start):
                break
        elif phase == "done":
            if link.pump(10.0, GONE, start):
                break
        elif phase in ("checking", "downloading"):
            if now - moved_at > (CHECK_S if phase == "checking" else STALL_S):
                raise Failed("the update stands still at %r, %d bytes in" % (phase, bytes_))
        else:
            raise Failed("the update window says %r%s" % (phase, ": " + msg if msg else ""))
    # Only listened to until the new image has confirmed itself: a line written
    # to a console that is booting can stop the boot (board.wait_for_desk).
    while not link.pump(5.0, (CONFIRMED,), start):
        now = clock.time()
        if now - install > INSTALL_S or now - max(install, link.heard) > SILENT_S:
            raise Failed("the new version was not confirmed: the last it said is %r"
                         % (link.lines[-1][:120] if link.lines else ""))
    steps["install"] = clock.time() - install
    link.pump(SETTLE_S)


# -- the verdict ---------------------------------------------------------------


def judge(found, stable, beta, now, boots):
    """What the update left wrong, each as a person reads it."""
    bad = []
    if (now["label"], now["version"]) != (beta["label"], beta["version"]):
        bad.append("it runs %s, not %s" % (now["label"], beta["label"]))
    lost = sorted((set(found["carts"]) | set(stable["carts"])) - set(now["carts"]) - retired())
    if lost:
        bad.append("%d cart%s gone: %s" % (len(lost), "" if len(lost) == 1 else "s", ", ".join(lost)))
    keys = moved(found, now)
    if keys:
        bad.append("settings moved: %s" % ", ".join(keys))
    if now["settings"].get(CHANNEL) != "unstable":
        bad.append("the channel did not outlive the update")
    if now["radio"] != found["radio"]:
        bad.append("the radio chip went from version %s to %s" % (found["radio"], now["radio"]))
    for what in ("watchdog", "crash"):
        if boots[what]:
            bad.append("%d %s restart%s: %s" % (len(boots[what]), what,
                                                 "" if len(boots[what]) == 1 else "s",
                                                 "; ".join(boots[what])))
    return bad


def check(name, dirs, rec, say=print):
    """One board, its port and session this process's; `rec` is filled as it
    goes, so a run that stops has said how far it came. The cart that stood
    open is ended before the cable's write, which saves it, and started again
    at the end."""
    stood = []
    try:
        _check(name, dirs, rec, say, stood)
    finally:
        if stood and stood[0]:
            with contextlib.suppress(OSError, RuntimeError):
                link = Link(name, dirs, say)
                try:
                    link.b.cmd("run %s" % stood[0], wait_for="REMOTE run", timeout=20.0)
                    link.pump(3.0)
                    if stood[2] and link.ask(FULL) is False:
                        link.do("ws.wm.full_key()")
                    wrong = link.b.state().get("cart_error")
                    if wrong and not stood[1]:
                        rec["stopped"] = [stood[0], wrong[:160]]
                finally:
                    link.close()


def _check(name, dirs, rec, say, stood):
    if not board.is_console(dirs[name]):
        raise NotRun("it has no update window")
    try:
        port = board.stable(board.resolve(name, dirs)[0])
        board.refuse_if_held(port)
    except board.BoardError as exc:
        raise NotRun(str(exc).splitlines()[0]) from None
    stable, beta = published(STABLE, name), published(BETA, name)
    rec.update(stable=stable["label"], beta=beta["label"])
    with tempfile.TemporaryDirectory() as tmp:
        image = os.path.join(tmp, "install.bin")
        if not release_store.Release(STABLE).download(install_name(stable), image):
            raise NotRun("the release has no %s" % install_name(stable))
        link = Link(name, dirs, say)
        try:
            st = board.state_or_none(link.b)
            if st is None:
                raise NotRun("its desktop is not running")
            found = take(link)
            rec.update(found=found["label"], carts_found=len(found["carts"]), channel=found["channel"])
            if not found["networks"]:
                raise NotRun("it knows no network")
            fmt = store_format(stable["label"])
            if found["store"] is None or fmt is None or found["store"] > fmt:
                raise NotRun("its store is in format %s and the release's is %s" % (found["store"], fmt))
            stood.extend((st.get("cart"), st.get("cart_error"), link.ask(FULL)))
            link.b.leave_cart()
            found = take(link)           # with the plays its end has counted
        finally:
            link.close()
        t = time.monotonic()
        boot, pieces = plan(name, dirs, port, image, stable)
        rec["written"] = True
        write(name, dirs, port, boot, pieces)
        rec["steps"]["cable"] = time.monotonic() - t
    link = Link(name, dirs, say)
    try:
        try:
            before = take(link)
            rec["bench"] = found["keys"] > before["keys"]
            if before["label"] != stable["label"]:
                raise Failed("after the cable it runs %s, not %s" % (before["label"], stable["label"]))
            at = len(link.lines)
            over_the_air(link, beta, rec["steps"])
            now = take(link)
            boots = restarts(link.lines[at:])
            rec.update(ends=now["label"], carts=len(now["carts"]), restarts=boots["restarts"],
                       watchdog=boots["watchdog"], crash=boots["crash"],
                       carts_new=sorted(set(now["carts"]) - set(found["carts"])),
                       radio=now["radio"])
            bad = judge(found, before, beta, now, boots)
        except (RuntimeError, OSError) as exc:
            rec["bad"] = [str(exc)]
            bad = rec["bad"]
        with contextlib.suppress(OSError):
            link.pump(1.0)
        try:
            left = give_back(link, found)
        except (RuntimeError, OSError) as exc:
            left = ["all of them (%s)" % str(exc)[:120]]
        if left:
            bad = bad + ["not put back: %s" % ", ".join(left)]
        rec["bad"] = bad
    finally:
        link.close()


# -- the lines -----------------------------------------------------------------


def line(rec):
    """A board's record as its one line, and under it the cart that ran before
    and no longer starts."""
    under = "\n%-11s %s ran before and no longer starts: %s" % (
        ("",) + tuple(rec["stopped"])) if rec.get("stopped") else ""
    head = "%-11s %-8s" % (rec["board"], {"ok": "ok", "failed": "FAILED"}.get(rec["result"], "not run"))
    way = "%s -> %s" % (rec.get("stable", "?"), rec.get("beta", "?"))
    was = ""
    if rec.get("written"):
        was = "; it ran %s%s before" % (rec.get("found", "?"),
                                        ", a bench image," if rec.get("bench") else "")
        if rec.get("ends"):
            was += " and ends on the beta"
    if rec["result"] != "ok":
        return "%s %s%s" % (head, "; ".join(rec.get("bad") or [rec.get("why") or "?"]), was + under)
    new = rec["carts_new"]
    return ("%s %s in %s, %s, %d carts%s, settings as before, %d restarts, no watchdog%s"
            % (head, way, timings.dur(sum(rec["steps"].get(k, 0) for k in ("check", "download", "install"))),
               CONFIRMED, rec["carts"], " (%d new)" % len(new) if new else "",
               rec["restarts"], was + under))


def one(name, dirs, out):
    """This process's board: its record into the file `out`. The exit code."""
    rec = {"board": name, "date": time.strftime("%Y-%m-%d %H:%M:%S"), "steps": {}, "result": "failed"}
    t0 = time.monotonic()
    try:
        with board_session.take(name, "tools/board.py update-check %s" % name):
            check(name, dirs, rec)
        rec["result"] = "failed" if rec["bad"] else "ok"
    except (NotRun, board_session.BoardSessionHeld, release_store.StoreError) as exc:
        rec.update(result="not run", why=str(exc))
    except (Failed, board.BoardError, RuntimeError, OSError) as exc:
        rec["bad"] = [str(exc).splitlines()[0]]
        if not rec.get("written"):
            rec.update(result="not run", why=rec["bad"][0])
    rec["steps"]["total"] = time.monotonic() - t0
    rec["steps"] = {k: round(v, 1) for k, v in rec["steps"].items()}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=2, sort_keys=True)
        f.write("\n")
    print(line(rec))
    return {"ok": 0, "failed": 1}.get(rec["result"], 2)


def here(dirs):
    """The consoles on a cable here, by what needs no open."""
    claimed = board.claim(board.port_table(), dirs, board.load_identities())
    return sorted(b for b, _how in claimed.values() if board.is_console(dirs[b]))


def main(argv=None, run=None, dirs=None):
    import board_pass
    dirs = board.boards() if dirs is None else dirs
    ap = argparse.ArgumentParser(prog="tools/board.py update-check",
                                 description="The published release, updated to the published beta "
                                             "over the air on each board; one line a board.")
    ap.add_argument("boards", nargs="*", metavar="{%s}" % ",".join(sorted(dirs)),
                    help="the [board] ota ids (default: every console on a cable here)")
    ap.add_argument("--logs", help="the log directory (default: one under $TMPDIR/board-pass)")
    ap.add_argument("--one", metavar="FILE", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    names = list(dict.fromkeys(a.boards)) or here(dirs)
    unknown = [n for n in names if n not in dirs]
    if unknown or not names:
        print("no such board: %s" % ", ".join(unknown) if unknown else "no console is on a cable here",
              file=sys.stderr)
        return 2
    if a.one:
        return one(names[0], dirs, a.one)
    run = run or board_pass.run_logged
    logdir = a.logs or board_pass.default_logdir()
    os.makedirs(logdir, exist_ok=True)
    print("update check: %s  (logs: %s)" % (", ".join(names), logdir), flush=True)

    def go(name):
        out = os.path.join(logdir, "%s.update.json" % name)
        log = os.path.join(logdir, "%s.update.log" % name)
        run([sys.executable, os.path.join(HERE, "board.py"), "update-check", name, "--one", out], log)
        try:
            with open(out, encoding="utf-8") as f:
                rec = json.load(f)
        except (OSError, ValueError):
            rec = {"board": name, "result": "failed", "steps": {},
                   "bad": ["the check itself stopped: %s" % log]}
        print(line(rec), flush=True)
        with contextlib.suppress(OSError):
            timings.record("update-check",
                           [(name if k == "total" else "%s/%s" % (name, k), v)
                            for k, v in sorted(rec["steps"].items(), key=lambda kv: kv[0] != "total")],
                           "ok" if rec["result"] == "ok" else "fail")
        return rec["result"]

    with ThreadPoolExecutor(max_workers=len(names)) as pool:
        got = list(pool.map(go, names))
    return 1 if "failed" in got else 2 if "not run" in got else 0


if __name__ == "__main__":
    sys.exit(main())
