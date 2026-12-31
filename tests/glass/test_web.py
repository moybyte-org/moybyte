# Map (grep -n a name to jump there):
#   Zero                              one Zero for the module: its port, its store, its numbers
#   Browser                           one headless Chrome kept for the suite
#   -- setup over the cable           Improv
#   -- the browser console            the loader, the pack, the sign-in
#   -- the claim: setup's password    the claim and SSH at once
#   -- the live socket                its echo, its requests, a pin, Moy Mesh's window
#   -- the fast console               the secure door
#   -- the board's Wi-Fi from its page  the page's networks
#   -- the terminal over SSH          edit, vi, pipes, deep folders
#   -- files and saves through the page  an upload, pmem, a full store
#   -- updates                        the update screen
#   -- across a reboot                a cart, a setting, the page reconnecting
#   -- Get Carts                      installs and reinstalls, the devices
#   -- works offline                  the add-on the page installs
#   -- the memory cycle               each runtime started and stopped, every memory read
#   -- the suite's heap trace         the heaps after every test
#   -- the consoles' web console      the add-on, the served page, sync, the two writers
"""The browser console, the live socket and SSH: the Zeros' suite (the XIAO,
`xiao_zero`, and the C3, `c3_zero`), and the consoles' web console.

    tools/board.py pass xiao_zero c3_zero       build, flash, reboot, the suite
    MOYBYTE_GLASS_BOARD=c3_zero MOYBYTE_GLASS_PORT=$(tools/board.py c3_zero port) \\
        .venv/bin/python -m pytest tests/glass -s

A Zero has no dev channel: the suite asks it over the cable through Improv
and the raw REPL (tests/zero_glass.py), and over the network through its
pages, which headless Chrome boots (firmware/web_runner/browsershot.mjs).

  SETUP OVER THE CABLE. The board's networks are saved and cleared, so it
  hosts its setup access point; a real Improv join follows, answered with
  the board's URL once it serves; then the saved networks go back. The network is the one the board is on, by its own saved
  password, or one of MOYBYTE_BENCH_WIFI's, a file in wifi.json's shape
  ({"networks": [{"ssid", "password"}]}): its first, or the one
  MOYBYTE_BENCH_SSID names. No password and no network's name prints
  (tests/glass_secrets.py), and a URL prints without its fragment (the claim).

  THE BROWSER CONSOLE. Both Zeros' consoles are online (`[web] console`),
  the root the loader, which boots the pack its image names from this machine's serve.py (run here on the port the image
  names) or the browser's cache. Both sign in and sync a cart.

  THE LIVE SOCKET. The page's echo round trip to its board (`__moyState().
  live.rtt`, one beat a second), bounded where power save (about 100 ms a
  round trip) cannot pass, and the board's internal RAM while the page holds
  the socket. The page signs in and asks every sealed route on it, and over
  HTTP the board refuses them 410 (the host's route table,
  tests/test_live_requests.py).

  GET CARTS. The page's Get Carts, driven by its keys, has the board
  install an official cart it lacks, remove the flash's Calc and get it
  back, and Get moybyte-org/carts' Moy Mesh, which needs a LoRa radio: a
  board whose board.toml has a `lora` row installs it, one without refuses
  it with nothing written; each ends as the board's lines say (an
  out-of-memory names its frames), with PAGE_FREE free while the page is
  open, and its internal heap after each is the idle one's within
  HEAP_SPREAD.

  A MATCH against a console and MOY MESH OVER LORA with a T-Deck are the
  pair stage's (test_pair.py).

THE MEMORY CYCLE. The consoles' cycle (tests/glass/test_perf.py,
tools/perf_drift.py's CYCLE) on what a Zero runs: an app's Lua service (the
Echo fixture) started and stopped, and on a board with the in-place loader
(`moy_xip`, the C3) a signed C module started, run and stopped, each
perf_pass.CYCLES times after one that warms it, every memory read after each
(internal RAM, PSRAM where there is any, the Python heap, the services' Lua
heap, the code area by kind). A leak past its floor fails; the leaks are the
record's `leak ` metrics, and Python and the compiled tier, which a Zero
runs no cart of, read None.

THE CLAIM. The password removed, the board serves no SSH; the cable's
fresh claim opens the console on its URL, the page sets the password and
pairs without loading again, saying what it does, SSH answers at once, and
Get Carts opens and lists.

WHAT A PERSON DOES WITH IT, past setup:
  the terminal over SSH (this machine's OpenSSH): `edit` and `vi` save what
    was typed, a pipe and its cap's message, `find`/`du`/`rm -r` over a deep
    folder, `cat` of 64 KB, a second session ending the first;
  files and saves through the page: a cart imported on it reads back byte
    for byte from the board and through another browser, a game's pmem is
    back after a reboot, a full store refuses a cart with a message and
    corrupts nothing;
  the update screen saying what the channel offers, installing nothing;
  a cart and a setting surviving a reset, the open page reconnecting across
    one and across a Wi-Fi drop (an Improv join to a network that is not
    there), a second browser displacing the first (owner, 2026-11-25);
  the mDNS name and the clock;
  and last, the heaps read after every test (Zero.look, nothing reset),
  whose internal RAM must not keep falling: the suite is the soak (a long
  one by hand: MOYBYTE_ZERO_SOAK_S seconds).
The board's internal RAM is printed where a test is about it: free from
`free` in the SSH session, and free with its largest block over the cable.

ONE BROWSER. The pages run in one headless Chrome kept for the suite
(browsershot.mjs --serve, `Browser`), paired once and loaded again for
each scenario; a scenario about a browser that never saw the board (a
first boot, a claim, a second browser, a read-back elsewhere) has one of
its own. Python drives a page in steps and reads the board between them,
so nothing waits on a guess of how long the board's side takes.

THE PASSWORD. A board with one is signed into with MOYBYTE_XIAO_ZERO_PASSWORD
or MOYBYTE_C3_ZERO_PASSWORD where it is set; otherwise the board gets a bench
one for the suite, and its own password file (or none) comes back with the
browsers it paired when the suite ends, so a password nobody here knows (a
person's, or a killed run's bench one) skips no test.

THE BOARD IS GIVEN BACK. Every file of the store but the carts' is read at
the start; at the end what is new goes, what changed is written back (the
networks, the password, the paired browsers), the board restarts on the
network it served on, and the store's tree is compared with the start's,
but a cart the suite updated to a newer version of itself (owner,
2026-12-06: the board pass may update each app).

THE NUMBERS. Internal RAM, the code area and the Lua heap idle, internal
RAM with the socket open, the Improv join, the
loader's and /sync's serving time, the page's boot and the claim's submit to
a live console. Where the pass names
a file (MOYBYTE_PERF_OUT, with MOYBYTE_PERF_IMAGE the image's stamp)
they are written there as one perf record (tools/perf_pass.py), which the
pass appends to the board's history for tools/perf_ledger.py.
"""

import ast
import base64
import contextlib
import gzip
import hashlib
import json
import os
import queue
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
import types
import urllib.error
import urllib.parse
import urllib.request
import warnings
import zlib

import pytest

import glass
import glass_leftovers
import glass_over
import on_glass
from glass import needs, check
import board_page
import web_e2e
from board_page import BoardPage
import zero_glass as Z
from glass_secrets import SecretBytes, bench_network, hide, networks
from on_glass import ROOT, _home_desk, web_console_add_on_fits_the_image

RUNNER = ROOT / "firmware" / "web_runner"
SERVING = re.compile(r"ZERO serving (\S+)\s+\(mDNS (\S+)\)")
# The secure door's grace (native/moy_net/moy_net.h), read where it is set.
MOY_TLS_IDLE_S = int(re.search(r"#define MOY_TLS_IDLE_MS (\d+)u", (
    ROOT / "native" / "moy_net" / "moy_net.h").read_text()).group(1)) / 1000
SETUP = "ZERO SETUP  join "
# What the store host keeps free and adds for the browser console's add-on,
# read where it is set.
ZH = dict((k, eval(v)) for k, v in re.findall(  # noqa: S307 -- integer products of the source
    r"^(ADDON_FILES|SEED_RESERVE) = ([\d *]+)$",
    (ROOT / "device" / "zero_host.py").read_text(), re.M))
STORE = "/moy"
CARTS = STORE + "/carts"
RECORD = STORE + "/installed.json"      # runtime/carts/cart_index.py's RECORD_NAME
MATCH_CARTS = ("Brick Siege Lua", "Brick Siege")
# The beats the live socket's echo is taken over, one a second.
RTT_BEATS = 30
# A match is played this much longer once it formed (MOYBYTE_MATCH_HOLD_S).
MATCH_HOLD_S = int(os.environ.get("MOYBYTE_MATCH_HOLD_S") or 5)
LIVE_LOG = re.compile(r"LIVE|live|WEBHOST|WEBAUTH|alloc|refus|busy|ssh", re.I)

sys.path.insert(0, str(ROOT / "tools"))
import board_config  # noqa: E402
import gen_web_blob  # noqa: E402
import perf_pass  # noqa: E402
from p4_autotest import P4Board  # noqa: E402


# -- the board ------------------------------------------------------------------


class Zero:
    """One Zero for the module: its port held open, what the store held at
    the start, the numbers taken."""

    def __init__(self, name, port, board_dir):
        self.name, self.dir = name, board_dir
        self.port = port
        cfg = board_config.load(board_dir)
        self.online = cfg.get("web", {}).get("console") == "online"
        self.pack = ROOT / os.path.dirname(cfg["flash"]["image"]) / "moybyte_web.pack"
        self.env_password = os.environ.get("MOYBYTE_%s_PASSWORD" % name.upper())
        hide(self.env_password)
        self.not_owed = Z.not_owed(board_dir)
        self.b = P4Board(self.port, board_dir=str(board_dir))
        self.url = self.local = None
        self.password = None
        self.before_tree = {}
        self.before_files = {}
        self.before_services = {}
        self.before_carts = {}
        self.kept, self.benched, self.edited = {}, set(), {}
        self.made = set()               # the carts a check made as a person does (`local.*`)
        self.taken, self.errors = {}, {}
        self.t0 = time.monotonic()
        self.out = None
        self._browser, self._browsers = None, 0
        self.resets, self.trace = 0, []
        self.leaks, self.conditions = {}, {}
        self.given_back = False
        self.deaf = []

    @contextlib.contextmanager
    def repl(self, then=None, clean=True):
        """The raw REPL, the store host stopped (`clean`: on an empty heap,
        tests/zero_glass.py's Repl.enter), then the board reset to its boot
        line; `then` the line that ends it (default: serving). A REPL that
        does not answer is reset through esptool once and entered again, so
        a check that left the board deaf still gets its store back."""
        r = Z.Repl(self.b.ser)
        try:
            r.enter(clean=clean)
        except Z.ReplError:
            self.restart()
            r = Z.Repl(self.b.ser)
            r.enter(clean=clean)
        try:
            yield r
        finally:
            self.restart(then)

    @contextlib.contextmanager
    def quiet(self):
        """The raw REPL with the host's loop stopped, then the loop taken up
        again where it stood (zero_host.pump), nothing reset: what runs on
        its own tasks (an app's service, the live socket) runs on."""
        r = Z.Repl(self.b.ser)
        r.enter(clean=False)
        try:
            yield r
        finally:
            self.b.ser.write(b"import zero_host\nzero_host.pump()\x04")
            self.b.ser.flush()
            r._until(lambda b: b"OK" in b, 10, "sign of the loop taken up again")

    def peek(self, expr):
        """`expr` evaluated with the host's loop stopped (`quiet`)."""
        with self.quiet() as r:
            return r.eval(expr)

    def look(self):
        """A serving board's heaps between two requests (`quiet`):
        {"py": (free, largest free run), "idf": (free, largest block,
        low-water), "modules": sys.modules, "py_one": whether "py" is the
        whole Python heap, "code": the code area (moy_code.stats), "lua":
        the app services' Lua bytes (Z.owned)}. The low-water is each heap region's own, summed;
        "py" is the first area of a Python heap made of more than one (the
        XIAO's grows into PSRAM), the whole heap of a board with one (the
        C3's)."""
        with self.quiet() as r:
            said = r.run(LOOK)
        gc_line = re.search(r"GC: total: (\d+), used: (\d+), free: (\d+)", said)
        run = re.search(r"max free sz: (\d+)", said)
        regions = ast.literal_eval(re.search(r"^IDF (.*)$", said, re.M).group(1))
        free, big = Z.internal_heap(regions)
        whole = int(re.search(r"^PYALL (\d+)", said, re.M).group(1))
        return {"py": (int(gc_line.group(3)), int(run.group(1)) * 16),
                "idf": (free, big, sum(r[3] for r in regions if r)),
                "modules": ast.literal_eval(re.search(r"^MODS (.*)$", said, re.M).group(1)),
                "py_one": whole == int(gc_line.group(1)), **Z.owned(said)}

    def restart(self, then=None):
        """A reset through esptool, as `tools/board.py ZERO reboot` makes it,
        and the port opened again. A soft reset is no way back on the C3: the
        heap its native blocks leave cannot hold a second start."""
        self.b.close()
        t = time.monotonic()
        run = subprocess.run([sys.executable, str(ROOT / "tools" / "board.py"), self.name,
                              "reboot", "--port", self.port],
                             capture_output=True, text=True, timeout=240, cwd=str(ROOT))
        up = [ln for ln in run.stdout.splitlines() if " is up on " in ln]
        assert run.returncode == 0 and up, "%s did not come back from its reset: %s" % (
            self.name, (run.stdout + run.stderr)[-800:])
        self.b = P4Board(self.port, board_dir=str(self.dir))
        self.resets += 1
        print("%s: reset and serving again in %.1f s" % (self.name, time.monotonic() - t))
        assert (then or "ZERO serving") in up[-1], up[-1]
        m = SERVING.search(up[-1])
        if m:
            self.url = m.group(1).rstrip("/")
            self.local = "http://" + m.group(2)
        return up[-1]

    def browser(self):
        """The suite's one browser, started at its first page or again
        after one that ended."""
        if self._browser is None or not self._browser.alive():
            self._browser = Browser(self, self.out / ("browser%d" % self._browsers))
            self._browsers += 1
        return self._browser

    def settle(self, quiet_s=10, most_s=300):
        """Its serial read until no line of the board's own work after a boot
        (the add-on's tidy, a Zero's step: "release:", "Moybyte carts:") has come for
        `quiet_s`, within `most_s`: a board just flashed fetches its release's
        carts first, and a suite started under that reads a busy board."""
        t0 = last = time.monotonic()
        busy = re.compile(r"release:|Moybyte carts:")
        while time.monotonic() - last < quiet_s and time.monotonic() - t0 < most_s:
            if any(busy.search(ln) for ln in _board_lines(self, 1.0)):
                last = time.monotonic()
        print("%s: its own work after the boot done in %.0f s" % (
            self.name, last - t0))

    def trace_look(self, test):
        """The heaps (`look`) after `test`, the suite's page left first, kept
        with the resets so far: the suite's heap trace."""
        if self._browser is not None:
            self._browser.leave()
        try:
            self.trace.append((test, self.resets, self.look()))
        except Exception as e:  # noqa: BLE001 -- a board a test left mid-reset reads nothing
            self.trace.append((test, self.resets, None))
            print("%s: no look after %s: %s" % (self.name, test, e))
        for _ in range(10):
            try:
                _get(self.url + "/sync", timeout=3)
                return
            except OSError:
                time.sleep(1)
        self.deaf.append(test)
        print("%s DOES NOT ANSWER after the look that followed %s: reset" % (self.name, test))
        self.restart()

    def take(self, name, value, samples=()):
        self.taken[name] = (value, list(samples))

    def close(self):
        if self._browser is not None:
            self._browser.close()
        self.b.close()


# An app's prefs file in its folder of the apps root, or its backup
# (runtime/carts/moy_docs.py's PREFS_NAME).
PREFS_FILE = re.compile(r"^%s/apps/[^/]+/\.?%%prefs(\.moybak)?$" % re.escape(STORE))


def _settings_row(line):
    """Whether `line` is a settings file's whole row: `key = <JSON>`."""
    key, eq, value = line.partition(" = ")
    try:
        json.loads(value)
    except ValueError:
        return False
    return bool(key and eq)


def _whole_rows(text, backup):
    """Whether `text` is a settings file whole, a `key = value` row a line; a
    backup's (`backup`) after the stamp line that names its text's length and
    CRC (runtime/carts/moy_fs.py)."""
    if backup:
        stamp, _, text = text.partition("\n")
        parts = stamp.split(" ")
        if (len(parts) != 3 or parts[0] != "#moyfs1" or int(parts[1]) != len(text.encode())
                or int(parts[2]) != zlib.crc32(text.encode())):
            return False
    return text.endswith("\n") and all(_settings_row(ln) for ln in text.splitlines())


def _snapshot(r):
    """(tree, {path: bytes}) of the store: every path's size, and the bytes
    of each file outside the carts' folders."""
    tree = r.tree(STORE)
    files = {p: r.read(p) for p, size in tree.items()
             if size >= 0 and not p.startswith(CARTS + "/")}
    wifi = STORE + "/wifi.json"
    if files.get(wifi) is not None:
        files[wifi] = SecretBytes(files[wifi])
        networks(files[wifi])           # its values are in no report
    return tree, files


def _manifests(r, tree):
    """{cart folder: its manifest's (id, version)} of the carts in `tree`."""
    got = {}
    for p in tree:
        folder, _, name = p.rpartition("/")
        if name == "manifest.json" and folder.rpartition("/")[0] == CARTS:
            try:
                m = json.loads(r.read(p))
                got[folder] = (m.get("id"), m.get("version"))
            except (TypeError, ValueError):
                pass
    return got


def _updated(z, r, now):
    """The cart folders the suite left at a newer version of the same cart
    than at the start: same id, a higher manifest version."""
    was = z.before_carts
    out = []
    for folder, (cid, ver) in _manifests(r, {p: s for p, s in now.items()
                                              if p.rpartition("/")[0] in was}).items():
        cid0, ver0 = was[folder]
        if cid == cid0 and isinstance(ver, int) and isinstance(ver0, int) and ver > ver0:
            out.append(folder)
    return out


def _bench_over(z, r, dst):
    """Before a check writes a bench copy over cart folder `dst`: what the
    folder held at the start, which the give-back writes back (a bench copy
    is no update of the cart, whatever its version), and the store's record
    of the install there taken out, which the give-back writes back too: the
    record names the files the install wrote, and Get Carts would read the
    bench copy as the install it records."""
    if dst not in z.kept:
        z.kept[dst] = {p: r.read(p) for p, size in r.tree(dst).items()
                       if size >= 0} if dst in z.before_tree else None
    z.benched.add(dst)
    got = r.read(RECORD)
    rec = json.loads(got) if got else {}
    folder = dst.rsplit("/", 1)[1]
    if folder in (rec.get("carts") or {}):
        del rec["carts"][folder]
        r.write(RECORD, json.dumps(rec).encode())


def _service_switch(r, app_id, on):
    """App `app_id`'s service switched on in the board's settings, the yes a
    bench copy never got (device/zero_svc.py, `wants`), or its switch taken
    out (`on` None). No consent record, so a page still asks its question."""
    r.run("import moy_docs as D\ns = D.load_system(%r) or {}\nc = s.setdefault('service_run', {})\n"
          "if %r is None:\n    c.pop(%r, None)\nelse:\n    c[%r] = %r\nD.save_system(s, %r)"
          % (CARTS, on, app_id, app_id, on, CARTS))


# The store's paths and the app services' switches as a suite found them, on
# the board from the suite's start to its give-back: a suite that was killed
# leaves it, and the next one tells from it what is that suite's
# (`_take_leftovers`).
FOUND = STORE + "/.on_glass_found"


def _services(r):
    """The switches of the app services in the board's settings, {app id: on}."""
    return r.eval("__import__('moy_docs').load_system(%r).get('service_run') or {}" % CARTS)


def _found(z):
    """What FOUND holds of the suite's start."""
    return json.dumps({"paths": sorted(z.before_tree), "service_run": z.before_services},
                      sort_keys=True).encode()


def _take_leftovers(r):
    """Before the store is recorded: the fixtures a suite that never closed
    left on it (glass_leftovers.sort_out), taken off, each with its own app's
    keys and no other's, and the service switches it moved put back."""
    had = r.read(FOUND)
    was = json.loads(had) if had else None
    if isinstance(was, list):               # an older checkout's, which kept the paths alone
        was = {"paths": was}
    since = None if was is None else was["paths"]
    tree = r.tree(STORE)
    found = [p.rsplit("/", 1)[1] for p in tree if p.rpartition("/")[0] == CARTS]
    got = r.read(RECORD)
    recorded = (json.loads(got).get("carts") or {}) if got else {}
    off, stay = glass_leftovers.sort_out(
        found, recorded,
        since=None if since is None else [p.rsplit("/", 1)[1] for p in since],
        edited=[f for f in found if CARTS + "/" + f + "/journal" in tree])
    for folder in off:
        r.remove(CARTS + "/" + folder)
        keys = STORE + "/system/keys/" + folder[:-len(".moy")]
        if keys in tree and (since is None or keys not in since):
            r.remove(keys)
    if was is not None and "service_run" in was:
        now = _services(r)
        for app_id in sorted(set(now) | set(was["service_run"])):
            on = was["service_run"].get(app_id)
            if now.get(app_id) != on:
                _service_switch(r, app_id, on)
                print("%s: %s's service switched %s, as a killed suite found it"
                      % (glass.BOARD, app_id, {None: "back to its own way"}.get(on, "on" if on else "off")))
    if had:
        r.remove(FOUND)
    said = glass_leftovers.say(off, stay)
    if said:
        glass_over.stored("at the opening, " + said)


def _give_back(z, r):
    """Put back the files a check wrote in a cart (`edited`), an updated cart's
    too, and the cart folders a bench copy holds (`_bench_over`), remove
    what is new and the code area's extents of a cart no longer there
    (device/zero_host.py's drop_gone), write back what changed, but a
    cart the suite updated (`_updated`): what differs after. A cart made as a
    person makes one (`local.*`) goes only where a check says it made it
    (`made`). Only on the store this suite listed, told by the list it left
    there (FOUND)."""
    assert r.read(FOUND) == _found(z), \
        "not the store this suite listed (no %s of its own): nothing given back" % FOUND
    for p, data in sorted(z.edited.items()):
        if r.read(p) is not None:
            r.write(p, data)
    z.edited.clear()
    for dst in sorted(z.benched):
        r.remove(dst)
        for p, data in sorted((z.kept[dst] or {}).items()):
            r.mkdirs(p.rsplit("/", 1)[0])
            r.write(p, data)
    z.benched.clear()
    now = r.tree(STORE)
    newer = tuple(f + "/" for f in _updated(z, r, now))
    off = []
    for p in sorted((p for p in now if p not in z.before_tree and p != FOUND), key=len):
        if p.startswith(newer) or any(
                p.startswith(q + "/") for q in now if q not in z.before_tree and q != p):
            continue
        if p.startswith(CARTS + "/local.") and p not in z.made:
            continue
        r.remove(p)
        off.append(p[len(STORE) + 1:])
    if off:
        glass_over.stored("at the close, taken off: " + ", ".join(off))
    r.run("import zero_host\nzero_host.drop_gone(%r)" % CARTS)
    for p, data in z.before_files.items():
        if r.read(p) != data:
            r.write(p, data)
    after = r.tree(STORE)
    if newer:
        print("%s: the suite updated %s" % (z.name, ", ".join(f[:-1] for f in newer)))
    left = sorted(i for i in set(after.items()) ^ set(z.before_tree.items())
                  if i[0] != FOUND and not i[0].startswith(newer))
    if not left:
        r.remove(FOUND)
    return left


def _bench_password():
    return "zero-bench-%s" % os.urandom(4).hex()


@pytest.fixture(scope="module")
def zero(tmp_path_factory):
    """The suite's Zero (MOYBYTE_GLASS_BOARD), held for the module."""
    with held(glass.BOARD, glass.PORT, glass.BOARD_DIR,
              tmp_path_factory.mktemp("browser"), _record) as z:
        yield z


@contextlib.contextmanager
def held(name, port, board_dir, out, record=lambda z: None):
    """One Zero for the block, with a password the suite knows, its browser's
    files in `out`: its store given back at the end, `record` what it took."""
    z = Zero(name, port, board_dir)
    z.out = out
    try:
        with z.repl(clean=False) as r:
            r.run("import gc\ngc.collect()")
            free, big = Z.internal_heap(r.eval("__import__('esp32').idf_heap_info(%d)"
                                               % Z.INTERNAL_HEAP))
            z.take("zero internal free idle", free / 1024.0)
            z.take("zero internal largest idle", big / 1024.0)
            Z.take_owned(z, Z.owned(r.run(Z.END_SERVICES + Z.OWNED)), "idle")
            r.clean()
            _take_leftovers(r)
            z.before_tree, z.before_files = _snapshot(r)
            z.before_services = _services(r)
            r.write(FOUND, _found(z))
            z.before_carts = _manifests(r, z.before_tree)
            had = z.before_files.get(STORE + "/system/password")
            if had and had.startswith(b"$moy2$") and z.env_password:
                z.password = z.env_password
            else:
                from runtime.system import ssh_service
                z.password = _bench_password()
                r.mkdirs(STORE + "/system")
                r.write(STORE + "/system/password",
                        (ssh_service.hashed(z.password, os.urandom(16).hex()) + "\n").encode())
        z.served_at = z.url
        z.settle()
        z.trace_look("the start")
        yield z
    finally:
        try:
            if not z.given_back:
                with z.repl() as r:
                    _give_back(z, r)
        finally:
            record(z)
            z.close()


@pytest.fixture(autouse=True)
def _heap_trace(request):
    """After every test on a Zero, its heaps for the suite's trace
    (Zero.trace_look), which test_zy_the_suite_keeps_the_board_s_ram reads."""
    z = request.getfixturevalue("zero") if "zero" in request.fixturenames else None
    yield
    if z is not None:
        z.trace_look(request.node.originalname)


def _record(z):
    out = os.environ.get("MOYBYTE_PERF_OUT")
    if not out:
        return
    stamp = os.environ.get("MOYBYTE_PERF_IMAGE") or "?"
    image = {"stamp": stamp, "flashed": bool(os.environ.get("MOYBYTE_PERF_IMAGE"))}
    rec = Z.zero_record(z.name, z.taken, z.errors, image, secs=time.monotonic() - z.t0,
                        leaks=z.leaks, conditions=z.conditions, not_owed=z.not_owed)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w") as f:
        json.dump(rec, f, indent=1)


# -- the browser ----------------------------------------------------------------


def _get(url, timeout=30):
    t = time.monotonic()
    with urllib.request.urlopen(url, timeout=timeout) as r:
        body, head = r.read(), r.headers
    return body, head, (time.monotonic() - t) * 1000


def _pack(z):
    with open(z.pack, "rb") as f:
        data = f.read()
    return hashlib.sha256(data[4096:]).hexdigest(), hashlib.sha256(data).hexdigest()


def _first_byte(url, timeout=30):
    """(ms to the answer's first bytes, its head, and ms to its last) of a
    GET of `url`."""
    t = time.monotonic()
    with urllib.request.urlopen(url, timeout=timeout) as r:
        t1 = time.monotonic()
        assert r.read(), url
    return (t1 - t) * 1000, (time.monotonic() - t) * 1000


def _mirrors(base):
    """The mirrors the loader the board at `base` serves names, in its order."""
    page = gzip.decompress(_get(base + "/")[0]).decode()
    return json.loads(re.search(r"\}\)\((\[.*?\])\)\.catch", page, re.S).group(1))


@pytest.fixture(scope="module")
def mirror(zero):
    """`_mirrored` for this module's Zero. Yields what it started (None:
    nothing)."""
    if not zero.online:
        yield None
        return
    with _mirrored(zero.url, _pack(zero)[0]) as server:
        yield server


@contextlib.contextmanager
def _mirrored(base, page):
    """For the online board at `base`, whose image names pack `page`, this
    worktree's serve.py on the port of the
    mirror on this machine the image names (gen_web_blob's DEV_PORT, unless
    the build was given MOYBYTE_WEB_MIRRORS), or the one already there when
    it serves this pack: a board pass serves it for its boards' suites
    (tools/board_pass.py, THE MIRROR IS THE PASS'S)."""
    here = "http://%s:" % gen_web_blob.lan_address()
    mine = [m for m in _mirrors(base) if m.startswith(here)]
    assert mine, "the image names no mirror on this machine (%s...)" % here
    port = int(mine[0][len(here):].split("/", 1)[0])
    url = "http://127.0.0.1:%d/console/%s.pack" % (port, page)
    server = None
    try:
        urllib.request.urlopen(url, timeout=2).read()
    except urllib.error.HTTPError:
        pytest.fail("port %d serves another tree's pack: stop that serve.py, or "
                    "build with MOYBYTE_WEB_MIRRORS naming another port" % port)
    except OSError:
        server = subprocess.Popen([sys.executable, "serve.py", str(port),
                                   "dist"], cwd=str(RUNNER),
                                  stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
        for _ in range(100):
            try:
                urllib.request.urlopen(url, timeout=1).read()
                break
            except OSError:
                time.sleep(0.1)
        else:
            server.terminate()
            pytest.fail("serve.py did not serve this tree's pack (is dist/ the one "
                        "the image was built from?)")
    try:
        yield server
    finally:
        if server is not None and server.poll() is None:
            server.terminate()
            server.wait(timeout=10)


def _offline_flags(zero):
    """Chrome flags for a browser that reaches the board alone: every other
    host, this machine's mirror and the site's included, goes through a
    proxy that answers nothing. The mirror itself stays up, as the other
    Zero's suite may be loading its pages from it (tools/board_pass.py, THE
    MIRROR IS THE PASS'S)."""
    return "--proxy-server=http://127.0.0.1:9 --proxy-bypass-list=%s" % (
        urllib.parse.urlsplit(zero.url).hostname)


def _scrub(text, z):
    return text.replace(z.password, "***") if z.password else text


class Browser:
    """One headless Chrome kept across scenarios (browsershot.mjs --serve),
    its profile its own for as long as it runs, so a page it paired stays
    paired. `run` loads the page where it is given a base or a query, else
    drives the page as the last scenario left it."""

    def __init__(self, z, out, flags=""):
        self.z = z
        out.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, MOY_PROFILE=str(out / "profile"))
        if flags:
            env["MOY_CHROME_FLAGS"] = (env.get("MOY_CHROME_FLAGS", "") + " " + flags).strip()
        self.proc = subprocess.Popen(["node", "browsershot.mjs", "--serve", str(out)],
                                     cwd=str(RUNNER), env=env, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, bufsize=1)
        self.lines = queue.Queue()
        self.ended = "it ended by itself"   # why it is gone, where it is
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def alive(self):
        return self.proc.poll() is None

    def run(self, steps, base=None, query=None, boot_ms=120000, out=None, env=None,
            on_line=None, check=True, timeout=600, quiet=False, strict=False):
        """The steps' output, scrubbed. `base` or `query` loads the page
        first (the board's URL and the handheld page by default), `env`
        names the files its file steps read, `on_line(line)` sees each line
        as it comes, `check` fails the test on a failed step, `quiet`
        prints none of it, `strict` makes a waitFor that runs out a failed
        step. A scenario that outlives `timeout` ends the browser, and one
        run after that fails with the reason."""
        assert self.alive(), "no browser to run this in: " + self.ended
        batch = {"steps": steps, "env": env or {}, "strict": bool(strict)}
        if base is not None or query is not None:
            batch.update(base=base or self.z.url, query=query or "?handheld=1&dev=1",
                         boot_ms=boot_ms)
        if out is not None:
            batch["out"] = str(out)
        self.proc.stdin.write(json.dumps(batch) + "\n")
        self.proc.stdin.flush()
        got, failed, end = [], None, time.monotonic() + timeout
        while True:
            try:
                line = self.lines.get(timeout=max(0.1, end - time.monotonic()))
            except queue.Empty:
                self.ended = "a scenario outlived its %d s, after:\n%s" % (
                    timeout, _scrub("".join(got), self.z)[-2000:])
                self.close()
                break
            if line is None:
                break
            m = re.match(r"BATCH END (\d+)$", line.strip())
            if m:
                failed = int(m.group(1))
                got.append(line)
                break
            got.append(line)
            if on_line is not None:
                on_line(line)
        text = _scrub(web_e2e.told("".join(got)), self.z)
        if not quiet:
            print(text[-4000:])
        if check:
            assert failed is not None, "the browser did not finish:\n" + text[-3000:]
            assert failed == 0 and "STEP FAILED" not in text, "%s\n...\n%s" % (
                "\n".join(re.findall(r"^boot -> .*$", text, re.M)), text[-3000:])
        return text

    def leave(self):
        """The page left for a blank one: its sockets to the board closed."""
        if self.alive():
            self.run([{"js": "location.replace('about:blank'), 1"}, {"wait": 500}],
                     check=False, quiet=True, timeout=30)

    def close(self):
        if self.proc.poll() is None:
            self.proc.stdin.close()
            try:
                self.proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=10)


@contextlib.contextmanager
def _fresh_browser(z, out, flags="", beside=False):
    """A browser of its own for a scenario about one that never saw the
    board. The suite's page is left first, as a board serves one browser at
    a time and a second one signing in takes it; `beside` keeps it, for the
    scenario about that."""
    if not beside and z._browser is not None:
        z._browser.leave()
    b = Browser(z, out, flags)
    try:
        yield b
    finally:
        b.close()


def _browse(z, base, steps, out, query="?handheld=1&dev=1", timeout=600, boot_ms=120000,
            env=None, on_line=None, check=True):
    """The suite's browser (`Zero.browser`) loaded at `base` with `query`
    and driven over `steps`: its output, scrubbed (Browser.run)."""
    return z.browser().run(steps, base=base, query=query, boot_ms=boot_ms, out=out, env=env,
                           on_line=on_line, check=check, timeout=timeout)


def _tagged(text, tag):
    """The JSON a `js` step returned as "<tag> <json>", the last of them."""
    found = None
    for line in text.splitlines():
        m = re.search(r'js -> "%s (.*)"$' % re.escape(tag), line.strip())
        if m:
            found = json.loads(json.loads('"%s"' % m.group(1)))
    return found


def sign_in(z):
    """The steps that type the board's password where the page asks for it,
    then wait for its sync to be live. The password is read from nowhere
    the page prints, and a failing step names no step's text."""
    pw = json.dumps(z.password)
    return [
        {"waitFor": "(function () { var p = document.getElementById('pin'); "
                    "var s = document.getElementById('s'); return !!(p && "
                    "getComputedStyle(p).display == 'flex') || !!(s && "
                    "s.textContent == 'live'); })()", "timeout": 120000},
        {"js": "(function () { var p = document.getElementById('pin'), "
               "f = document.getElementById('pinf'), b = document.getElementById('pinb'); "
               "if (!p || !f || !b || getComputedStyle(p).display != 'flex') return 'paired'; "
               "f.value = %s; b.click(); return 'typed'; })()" % pw},
        {"waitFor": "(function () { var s = document.getElementById('s'); "
                    "return !!(s && s.textContent == 'live'); })()", "timeout": 120000},
    ]


def card_up(pattern, timeout=60000):
    """The steps that wait for the console's card whose title or lines match
    the JS regex `pattern` to be on the glass: open in the console's state, then a
    frame drawn after that (`frames`). A key the console takes before the
    card's first frame leaves the card with no focus, and the next Enter
    answers No: the page's open runs between frames, so a key sent the
    moment the state shows the card can be taken first."""
    return [
        {"js": "window.__cardAt = null, 1"},
        {"waitFor": "window.__moyState().then(function (s) { "
                    "if (!(s.card && %s.test([s.card.title].concat(s.card.lines).join(' ')))) "
                    "return false; "
                    "if (window.__cardAt == null) window.__cardAt = s.frames; "
                    "return s.frames > window.__cardAt; })" % pattern, "timeout": timeout},
    ]


def _needs_password(z):
    if not z.password:
        pytest.skip("%s has a password and MOYBYTE_%s_PASSWORD is not set"
                    % (z.name, z.name.upper()))


# -- setup over the cable ---------------------------------------------------------


def _home_network(zero):
    """(ssid, password) to join: the bench network MOYBYTE_BENCH_WIFI names,
    else the one the board is on, from its own saved networks; None where it
    is on none it saved."""
    net = bench_network()
    if net is not None:
        return net
    with zero.quiet() as r:
        said = r.run("import zero_host\nprint(repr(zero_host.make_wifi('t').link()[1]))")
    on = ast.literal_eval(said.strip().splitlines()[-1])
    saved = networks(zero.before_files.get(STORE + "/wifi.json"))
    return (on, saved[on]) if on in saved else None


@needs("headless")
def test_improv_over_the_cable_joins_a_board_with_no_network(zero):
    """Its saved networks put aside, the board hosts its setup access point;
    an Improv join over the cable puts it on `_home_network` and answers
    with its URL once it serves, the form's module gone; its own networks then
    go back, and it serves on the network it served on. They wait on the board, in a file beside
    their own, so a run cut short loses none."""
    net = _home_network(zero)
    if net is None:
        zero.errors["zero improv join"] = why = (
            "no network to join: the board is on none it saved, and "
            "MOYBYTE_BENCH_WIFI (a wifi.json) is not set")
        pytest.skip(why)
    ssid, password = net
    wifi, aside = STORE + "/wifi.json", STORE + "/wifi.aside"
    had = zero.before_files.get(wifi) is not None
    try:
        with zero.repl(then=SETUP) as r:
            if had:
                r.run("import os\nos.rename(%r, %r)" % (wifi, aside))
            r.run("import moy_net\nmoy_net.wifi_disconnect()")
        imp = Z.Improv(zero.b.ser)
        st, _urls = imp.state()
        assert st == 0x02, "the board in setup answers READY, not %r" % st
        st, urls, secs, err = imp.join(ssid, password)
        print("%s: Improv joined in %.1f s: %s" % (zero.name, secs, [Z.bare(u) for u in urls]))
        assert err is None, "the join failed with Improv error %d" % err
        assert st == 0x04, "the board answers PROVISIONED, not %r" % st
        zero.take("zero improv join", secs * 1000.0)
        assert urls and urls[0].startswith("http://") and "#id=" in urls[0], \
            [Z.bare(u) for u in urls]
        assert any(u.startswith("http://") and ".local/" in u for u in urls[1:]), \
            [Z.bare(u) for u in urls]
        assert zero.peek("'zero_setup' in __import__('sys').modules") is False, \
            "the setup form's module stays on a board that serves"
    finally:
        with zero.repl() as r:
            if not had:
                r.remove(wifi)
            elif r.run("import os\nprint('wifi.aside' in os.listdir(%r))" % STORE).strip() == "True":
                r.remove(wifi)
                r.run("import os\nos.rename(%r, %r)" % (aside, wifi))
            r.run("import moy_net\nmoy_net.wifi_disconnect()")
    assert zero.url == zero.served_at, "back on its network at %s, not %s" % (
        zero.url, zero.served_at)


# -- the browser console ------------------------------------------------------------


@needs("headless")
def test_sync_names_the_pack_the_image_names(zero):
    """GET /sync carries both digests of the pack this build wrote beside
    the image; `local` says whether the board serves its copy: a Zero, whose
    console is online, keeps none unless its owner chose Works offline;
    `tls` that it opens the secure door (native/moy_net/moy_net.h, HTTPS on
    demand), where its board defines MOY_NET_HTTPS."""
    page, whole = _pack(zero)
    doc = json.loads(_get(zero.url + "/sync")[0])
    want = {"sync": 1, "page": page, "pack": whole, "local": 0 if zero.online else 1}
    if any(re.search(r"#define MOY_NET_HTTPS\s+\(1\)", h.read_text())
           for h in zero.dir.glob("boards/*/mpconfigboard.h")):
        want["tls"] = 1
    assert doc == want


@needs("headless")
def test_the_root_and_what_a_page_load_costs_the_board(zero):
    """`/` is gzipped: on an online board the loader, never cached, naming
    this machine's serve.py first; on the XIAO the console's page. The board
    serves it inside its loop, so its serving time is the stall a page load
    costs (#256). The first byte is the wait the board's loop controls and
    gates; the whole transfer is the air's time and is recorded ungated
    (zero_glass.UNGATED)."""
    body, head, _ms = _get(zero.url + "/")
    assert head.get("Content-Encoding") == "gzip"
    page = gzip.decompress(body).decode()
    if zero.online:
        assert "no-cache" in head.get("Cache-Control")
        mirrors = _mirrors(zero.url)
        assert mirrors[-1] == gen_web_blob.SITE_MIRROR and len(mirrors) == 2, mirrors
    else:
        assert "<canvas id=cv" in page, "the root is the console's page"
    first, whole = zip(*[_first_byte(zero.url + "/") for _ in range(10)])
    zero.take("zero page first byte", statistics.median(first), first)
    zero.take("zero page root", statistics.median(whole), whole)
    sync = [_get(zero.url + "/sync")[2] for _ in range(10)]
    zero.take("zero page sync", statistics.median(sync), sync)
    print("%s /: %d B, its first byte in %.0f ms median, the whole in %.0f ms "
          "median, %.0f ms max over 10; /sync in %.0f ms median"
          % (zero.name, len(body), statistics.median(first),
             statistics.median(whole), max(whole), statistics.median(sync)))


BOOTED = "window.__moyState().then(function (s) { return s && s.stack ? " \
         "Math.round(performance.now()) : 0; })"
# The page reloaded, and the page it leaves gone: that one still answers for as
# long as the board takes to send the next, so a wait begun at once reads it.
RELOAD = [{"js": "window.__leaving = 1, location.reload(), 1"},
          {"waitFor": "!window.__leaving", "timeout": 30000}]


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_chrome_boots_the_console(zero, mirror, tmp_path):
    """Signed in, the console boots in Chrome, then again on a reload: on an
    online board the first from this machine's serve.py, checked, and the
    reload from this origin's cache, over the IP and over `.local` (§11). The
    reload's boot, to the console's first state, is the page's boot cost. A
    board with a password boots no console in a browser it has not paired."""
    _needs_password(zero)
    steps = [{"js": "'FIRST ' + JSON.stringify({boot: window.moyBoot || null})"}] + \
        sign_in(zero) + [
             {"js": "'LINK ' + JSON.stringify((document.getElementById('s') || {}).textContent"
                    " || null)"},
             {"waitFor": BOOTED, "timeout": 120000},
             *RELOAD,
             {"waitFor": BOOTED, "timeout": 120000},
             {"js": "'BOOT ' + JSON.stringify({boot: window.moyBoot || null})"}]
    for name, base in (("ip", zero.url), ("local", zero.local)):
        if base is None:
            continue
        with _fresh_browser(zero, tmp_path / name) as b:
            out = b.run(steps, base=base, query="?handheld=1&dev=1")
        boot = _tagged(out, "BOOT")
        took = [float(v) for v in re.findall(r"waitFor -> (\d+)", out)]
        assert len(took) == 2 and all(took), (
            "over %s the console did not boot, then boot again on the reload (ms: %s); "
            "its sync said %r once signed in" % (name, took, _tagged(out, "LINK")))
        if name == "ip":
            zero.take("zero page reload boot", took[-1], took[-1:])
        if zero.online:
            first = _tagged(out, "FIRST")
            assert first and first["boot"]["from"].startswith("http://"), first
            assert boot and boot["boot"] and boot["boot"]["from"] == "cache", boot


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_console_signs_in_and_syncs_a_cart(zero, mirror, tmp_path):
    """Booted, the console pairs with the password, makes a cart through the
    real UI (+New, and Enter on the New picker's second row: the Python game),
    and after a reload (the board's pull) the shelf it pulled holds
    it, which goes after: a C3's store has no room to spare for the checks
    after it (Moybyte Island's)."""
    _needs_password(zero)
    made = CARTS + "/local.new_cart.moy"
    zero.made.add(made)
    steps = sign_in(zero) + [
        {"wait": 1500}, {"click": [117, 9]}, {"wait": 1500},
        {"click": [160, 100]}, {"wait": 800},
        {"key": "ArrowDown"}, {"wait": 200}, {"key": "Enter"}, {"wait": 8000},
        *RELOAD,
        {"waitFor": "document.getElementById('s').textContent == 'live'", "timeout": 120000},
        {"js": "pzAsk(), 1"}, {"wait": 1000},
        {"js": "(window.__moyCarts || []).join(',')"},
    ]
    try:
        out = _browse(zero, zero.url, steps, tmp_path / "sync")
        assert "local.new_cart.moy" in out.rsplit("js ->", 1)[-1], out[-2000:]
    finally:
        if made not in zero.before_tree:
            with zero.repl() as r:
                r.remove(made)


# -- the claim: setup's password ----------------------------------------------------------


# Whether the board's SSH server serves, and whether it was refused for
# memory (device/zero_shell.py: THE SWITCH, THE FLOOR).
SSH_STATE = ("(lambda z, s: (bool(s.status() and s.status()[0]), z._state['refused']))"
             "(__import__('zero_shell'), __import__('ssh_service'))")


def _needs_ssh(z):
    """Skips a test of the board's shell (SSH, or the page's Terminal, a
    face of the same server) where its person switched SSH off in the page's
    Settings, Running in the background, or it was refused for memory beside a service. Its
    password is set (`_needs_password`)."""
    serving, refused = z.peek(SSH_STATE)
    if not serving:
        pytest.skip("SSH is off on this board (%s)"
                    % ("refused: not enough memory" if refused else "switched off"))


def _ssh_banner(z, timeout=3.0):
    """The SSH server's first line at the board's port 22, or None when
    nothing answers there."""
    import socket
    host = z.url.split("//", 1)[1].split("/", 1)[0].split(":", 1)[0]
    try:
        with socket.create_connection((host, 22), timeout=timeout) as s:
            s.settimeout(timeout)
            return s.recv(64).split(b"\r\n", 1)[0].decode(errors="replace")
    except OSError:
        return None


# What the page's card and the worker's answers did from the password's
# submit on, in ms: the card's changes [ms, class, heading, line, the card's
# display, the field's], `claimed`, `key`, and an unload, which a pairing
# that goes on with the boot never makes.
CLAIM_WATCH = """(function () {
  var t0 = Date.now(), T = {t0: t0, cards: []}, last = "";
  function keep() { try { sessionStorage.setItem('moyClaim', JSON.stringify(T)); } catch (e) {} }
  function card() { var p = document.getElementById('pin'), h = document.getElementById('pinh'),
      m = document.getElementById('pinm'), r = document.getElementById('pinr');
    var c = [p.className, h ? h.textContent : '', m.textContent,
             getComputedStyle(p).display, getComputedStyle(r).display];
    var k = JSON.stringify(c);
    if (k != last) { last = k; T.cards.push([Date.now() - t0].concat(c)); keep(); }
    return c; }
  WORKER.addEventListener('message', function (e) {
    var t = e.data && e.data.t;
    if ((t == 'claimed' || t == 'key' || t == 'pair') && !(t in T)) { T[t] = Date.now() - t0; keep(); } });
  addEventListener('pagehide', function () { T.unload = Date.now() - t0; card(); keep(); });
  setInterval(card, 50);
  var f = document.getElementById('pinf'), b = document.getElementById('pinb');
  f.value = %s; b.click();
  return 'CARD ' + JSON.stringify(card());
})()"""


@needs("headless")
def test_a_claim_sets_the_password_and_ssh_answers_at_once(zero, mirror, tmp_path):
    """With no password the board serves no SSH. The cable's fresh claim
    (Improv's 0xF0) opens the console on the URL it answers, whose prompt
    chooses the password: from the submit the card says what it does (never a
    bare prompt) while the board's curve runs, the console signs in without
    loading the page again, and the SSH server answers at once, with no
    reboot. The steps' times are the setup's: the page to its prompt, then
    from the submit the claim, the pairing and the console live."""
    if zero.password:
        _needs_ssh(zero)
    pw = zero.password or _bench_password()
    with zero.repl() as r:
        r.remove(STORE + "/system/password")
    assert _ssh_banner(zero) is None, "SSH answers a board with no password"
    urls, err = Z.Improv(zero.b.ser).claim()
    assert err is None and urls and "&claim=" in urls[0], [Z.bare(u) for u in urls]
    frag = urls[0].split("#", 1)[1]
    zero.password = pw
    steps = [
        {"waitFor": "(function () { var p = document.getElementById('pinp'); "
                    "return !!p && getComputedStyle(document.getElementById('pin')).display "
                    "== 'flex' && p.textContent.indexOf('Choose') == 0 && "
                    "Math.round(performance.now()); })()", "timeout": 120000},
        {"js": CLAIM_WATCH % json.dumps(pw)},
        {"waitFor": "document.getElementById('s').textContent == 'live'", "timeout": 120000},
        {"js": "'TIMES ' + JSON.stringify({t: JSON.parse(sessionStorage.getItem('moyClaim')), "
               "live: Date.now()})"},
    ] + _get_carts_steps()
    log = []
    with _fresh_browser(zero, tmp_path / "claim") as b:
        out = b.run(steps, query="?handheld=1#" + frag, boot_ms=1000,
                    on_line=lambda _l: log.extend(_board_lines(zero)))
    took = [float(v) for v in re.findall(r"waitFor -> (\d+)", out)]
    times = _tagged(out, "TIMES")
    t = times["t"]
    live = times["live"] - t["t0"]
    split = {"prompt": took[0] if took else None, "claimed": t.get("claimed"),
             "key": t.get("key"), "live": live}
    print("%s: claim, from the page's load to its prompt, then from the submit (ms): %s"
          % (zero.name, json.dumps(split)))
    print("%s: the card from the submit: %s" % (zero.name, json.dumps(t["cards"])))
    zero.take("zero claim to live", float(live))
    asks = [c for c in t["cards"] if c[4] == "flex" and c[5] != "none"]
    assert not asks, "the card asked for something after the submit: %s" % asks
    assert t.get("claimed") and t.get("key") and "pair" not in t, t
    assert "unload" not in t, "the pairing loaded the page again"
    banner = _ssh_banner(zero)
    assert banner and banner.startswith("SSH-2.0"), \
        "SSH does not answer after the claim set the password: %r" % banner
    _get_carts_listed(zero, out, log)


# What Get Carts is, opened on the page signed in: its state a while after it
# opened, the shelves' fetch run (the page lists them itself on an online
# board, carts_link.BoardCheck).
GET_CARTS = "moybyte.get_carts.moy"
GET_CARTS_TITLE = "Get Carts"
BOARD_TROUBLE = re.compile(r"Traceback|MemoryError|out of memory|Errno|refused|abort|panic",
                           re.I)


def _get_carts_steps():
    """The steps that open Get Carts on the signed-in page (its key kept,
    so the load signs in unasked), wait for it to list, and report."""
    return [
        {"js": "location.search = '?handheld=1&dev=1&cart=%s', 1" % GET_CARTS},
        {"wait": 3000},
        {"waitFor": "document.getElementById('s').textContent == 'live'", "timeout": 120000},
        {"waitFor": "window.__moyState().then(function (s) { return s.cart == '%s'; })"
                    % GET_CARTS_TITLE, "timeout": 60000},
        {"waitFor": ON_SHELF, "timeout": 90000}, {"wait": 2000},
        {"js": "window.__moyState().then(function (s) { return 'GETCARTS ' + JSON.stringify("
               "{cart: s.cart, error: s.cart_error, notice: s.notice, screen: s.screen}); })"},
        {"shot": "get_carts"},
    ]


def _board_lines(z, secs=0.02):
    """The board's serial lines that came since the last read (its log)."""
    try:
        return [ln for ln in z.b.drain(secs) if ln.strip()]
    except Exception:  # noqa: BLE001 -- a port mid-reset reads nothing
        return []


def _get_carts_listed(z, out, log):
    """Get Carts opened and stayed up with no error, and the board's log
    while it listed says nothing went wrong."""
    got = _tagged(out, "GETCARTS")
    trouble = [ln for ln in log if BOARD_TROUBLE.search(ln)]
    print("%s: Get Carts %s; the board's lines meanwhile: %s" % (z.name, got, log[-15:]))
    assert got and got["cart"] == GET_CARTS_TITLE, "Get Carts did not open: %s" % got
    assert not got["error"] and not got["notice"], "Get Carts says: %s" % got
    assert not trouble, "the board's log while Get Carts listed: %s" % trouble


# -- the live socket --------------------------------------------------------------------


LIVE = ("window.__moyState().then(function (s) { return '%s ' + JSON.stringify("
        "{live: s.live && {opens: s.live.opens, drops: s.live.drops, rtt: s.live.rtt}, "
        "link: s.link}); })")


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_live_socket_answers_without_power_save(zero, mirror, tmp_path):
    """The page's echo over its live socket, a beat a second, with the
    station's power save off while the page holds the socket. The mode is read
    from the radio's driver, not guessed from the echo: the way through the
    air is 9 to 21 ms in the median with nobody else on it and 19 to 89
    beside a board that sends all it can, as `ping` to the board shows too,
    so the echo is recorded and held only to coming back. The
    board's internal RAM is read while the page still holds the socket."""
    _needs_password(zero)
    steps = sign_in(zero) + [
        {"waitFor": "window.__moyState().then(function (s) { return !!(s.live && "
                    "s.live.rtt.length >= %d); })" % RTT_BEATS,
         "timeout": (RTT_BEATS + 60) * 1000},
        {"js": LIVE % "RTT"},
    ]
    out = _browse(zero, zero.url, steps, tmp_path / "live", query="?dev=1&desktop=1",
                  check=False)
    log = [ln for ln in zero.b.drain(0.5) if LIVE_LOG.search(ln)]
    with zero.quiet() as r:
        r.run("import gc\ngc.collect()")
        heap = Z.internal_heap(r.eval("__import__('esp32').idf_heap_info(%d)" % Z.INTERNAL_HEAP))
        live = r.eval("__import__('moy_net').live_stats()")
        saves = r.eval("__import__('moy_net').wifi_ps()")
    got = _tagged(out, "RTT")
    assert got and got["live"], "the page opened no live socket:\n" + out[-2000:]
    samples = got["live"]["rtt"]
    assert samples, ("the socket echoed nothing: the page's opens %s, drops %s, link %s; "
                     "the board's live_stats %s, internal RAM %s; its log: %s") % (
        got["live"]["opens"], got["live"]["drops"], got["link"], live, heap, log[-12:])
    med, p90 = Z.rtt(samples)
    zero.take("zero live rtt median", med, samples)
    zero.take("zero live rtt p90", p90, samples)
    if heap is not None and got["live"]["opens"]:
        zero.take("zero internal free live", heap[0] / 1024.0)
        zero.take("zero internal largest live", heap[1] / 1024.0)
    print("%s live echo over %d beats: median %.1f ms, p90 %.1f ms, max %.1f ms; "
          "internal RAM with the socket open: %s"
          % (zero.name, len(samples), med, p90, max(samples), heap))
    assert saves == 0, "the station's power save is on (mode %r) with a page's socket open" % saves
    assert not got["live"]["drops"], "the page lost its socket %d times" % got["live"]["drops"]
    assert heap is not None, "the board's RAM was not read with the socket open"


REQS = ("window.__moyState().then(function (s) { return '%s ' + JSON.stringify("
        "{reqs: s.live && s.live.reqs, opens: s.live && s.live.opens}); })")


def _page_held(zero, tmp_path, name, query):
    """A board just reset, a browser that never saw it signed in (the
    pairing's curve on the board), booted, reloaded (signed in by its key)
    and then held open: (the reload's boot in ms from the page's start, the
    page's live figures, the board's internal (free, largest, low-water
    since the reset, the pairing's included) and its live_stats, read while
    the page holds it)."""
    zero.restart()
    steps = sign_in(zero) + [{"waitFor": BOOTED, "timeout": 120000},
                             *RELOAD,
                             {"waitFor": BOOTED, "timeout": 120000}, {"wait": 5000},
                             {"js": REQS % "HELD"}]
    with _fresh_browser(zero, tmp_path / name) as b:
        out = b.run(steps, query=query, check=False)
        held = _tagged(out, "HELD")
        heap = live = None
        if held:
            with zero.quiet() as r:
                r.run("import gc\ngc.collect()")
                info = r.eval("__import__('esp32').idf_heap_info(%d)" % Z.INTERNAL_HEAP)
                heap = Z.internal_heap(info) + (sum(x[3] for x in info if x),)
                live = r.eval("__import__('moy_net').live_stats()")
    took = [float(v) for v in re.findall(r"waitFor -> (\d+)", out)]
    assert took and held and heap is not None, out[-3000:]
    return took[-1], held, heap, live


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_page_signs_in_and_asks_on_its_live_socket_alone(zero, mirror, tmp_path):
    """The page signs in on its live socket and asks every sealed route
    there -- its boot's pulls and probes and every one after
    (native/moy_net/moy_live.c, THE SIGN-IN and THE REQUESTS) -- so the board
    serves the page one connection. From a reset board: the page's boot, its
    internal RAM with the page held open, and the requests the board took
    on the socket. That over HTTP the sign-in and every sealed route answer
    410 is the route table's, the host's to check
    (tests/test_live_requests.py)."""
    _needs_password(zero)
    boot, held, heap, live = _page_held(zero, tmp_path, "socket", "?dev=1&desktop=1")
    zero.take("zero page boot socket", boot, [boot])
    zero.take("zero internal free held socket", heap[0] / 1024.0)
    zero.take("zero internal largest held socket", heap[1] / 1024.0)
    zero.take("zero internal low-water held socket", heap[2] / 1024.0)
    print("%s on its socket: boot %.0f ms; internal %d free, %d largest, %d low-water; "
          "page %s; socket requests %s" % (zero.name, boot, heap[0], heap[1], heap[2],
                                            held, live[15] if len(live) > 15 else None))
    assert held["reqs"] >= 3 and live[15] >= 3, (held, live)


PIN_LIGHT = "moybyte.pin_light.moy"
PINS_STATE = ("window.__moyState().then(function (s) { return 'PINS ' + JSON.stringify("
              "{gpio: s.gpio, live: s.live && {opens: s.live.opens, drops: s.live.drops}}); })")
PIN_PRESSES = 24
# A press's answer is read on a frame, 16.7 ms apart at best: past this it
# missed the next one.
PIN_NEXT_FRAME_MS = 20


@needs("headless")
@check("lease")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_pin_write_reaches_the_pin_and_comes_back(zero, mirror, tmp_path):
    """Pin Light on the page, its A pressed again and again: each press is a
    pin_write of the board's LED and its next draw a pin_read of it, so the
    page's queue (firmware/web_runner/gpio_link.py) times each write to the
    board's report of that level. Two arms: the live socket's pins
    (native/moy_net/moy_live.c, THE PINS) and /gpio's 33 ms batches
    (`?pins=0`), the write-to-read-back round trips of each taken. The
    socket's answers miss the next frame less often than the batches' (their
    medians can tie at the one frame both have to wait)."""
    _needs_password(zero)
    roster = board_config.roster_only(str(zero.dir)) + board_config.roster_install(str(zero.dir))
    if PIN_LIGHT[:-4] not in roster:
        pytest.skip("%s's roster has no Pin Light" % zero.name)
    arms = {}
    for arm, extra in (("http", "&pins=0"), ("socket", "")):
        steps = sign_in(zero) + [
            {"waitFor": "window.__moyState().then(function (s) { return !!(s.gpio && "
                        "s.gpio.live === %s); })" % ("false" if extra else "true"),
             "timeout": 120000},
            {"wait": 3000}] + _keys(*("z",) * PIN_PRESSES, wait=400) + [{"js": PINS_STATE}]
        out = _browse(zero, zero.url, steps, tmp_path / arm,
                      query="?handheld=1&dev=1&cart=%s%s" % (PIN_LIGHT, extra))
        got = _tagged(out, "PINS")
        assert got and got["gpio"], out[-2000:]
        rt = got["gpio"]["rt"]
        assert len(rt) >= PIN_PRESSES // 2, (arm, got)
        arms[arm] = rt
        med, p90 = Z.rtt(rt)
        zero.take("zero pin write to read-back median %s" % arm, med, rt)
        zero.take("zero pin write to read-back p90 %s" % arm, p90, rt)
        print("%s pins over %s: write to read-back over %d presses: min %d, median %.1f, "
              "p90 %.1f, max %d ms; live %s" % (zero.name, arm, len(rt), min(rt), med, p90,
                                                max(rt), got["live"]))
    late = {arm: sum(t > PIN_NEXT_FRAME_MS for t in rt) / len(rt) for arm, rt in arms.items()}
    print("%s pins past the next frame: %s" % (zero.name, late))
    assert late["socket"] < late["http"], (late, arms)


MESH_CART = ROOT / "tests" / "fixtures" / "apps" / "moymesh.moy"
MESH_ID = "moymesh"
MESH_SVC = ("window.__moyState().then(function (s) { return 'MESH ' + JSON.stringify("
            "{cart: s.cart, svc: s.svc, devs: s.devs}); })")
MESH_TEXT = "hi-from-the-page"
# The radio's owner where the board has one: an image without the LoRa stack
# has no moy_lora module (board.toml's `lora` row, MOY_LORA_STACK).
RADIO_OWNER = "__import__('moy_lora').owner()" if "lora" in glass.CAPS else "None"
SVC_LOOK = ("(lambda s: (s.info(), __import__('moycore').svc_budget(), "
            "s.prefs.rows('moymesh').get('log', None), %s, "
            "__import__('moy_log').read(0, 32), __import__('moy_net').live_stats()[16:18]) "
            "if s else None)"
            "(__import__('zero_host').SERVICES[0])" % RADIO_OWNER)


MEM_LOOK = ("(lambda e: (__import__('gc').collect(), e.idf_heap_info(%d), "
            "e.idf_heap_info(0x400)))(__import__('esp32'))" % Z.INTERNAL_HEAP)


def _mem(zero):
    """(internal free, internal largest, PSRAM free) bytes, nothing reset."""
    _, internal, psram = zero.peek(MEM_LOOK)
    free, largest = Z.internal_heap(internal)
    return free, largest, sum(x[1] for x in psram if x)


def _svc_look(zero):
    """The board's services, its services' budget, Moy Mesh's log of
    messages, the radio's owner, the OS log and the live socket's apps'
    messages up and down, nothing reset."""
    return zero.peek(SVC_LOOK)


# The lease owner the radio check opens the radio as: no process's pid.
RADIO_PROBE_OWNER = 0x7FFE
# A pin's level read with each pull: two answers when nothing drives it.
PIN_PULLS = ("(lambda P: [P(%d, P.IN, P.PULL_DOWN).value(), P(%d, P.IN, P.PULL_UP).value()])"
             "(__import__('machine').Pin)")


@needs("headless")
@check("lora")
def test_the_board_s_lora_radio_answers(zero):
    """The board's LoRa radio (its `lora` row) opens: the driver resets the
    chip and reads its version over SPI (native/moy_net/moy_lora.c's
    radio_up), and closes it again. Every check of Moy Mesh after this one
    stands on it, so a radio that does not answer fails here by name rather
    than as a service that never holds it. A BUSY line that follows the
    pull it is read with is a chip nobody powers: the module is off its
    connector."""
    row = next(r for r in board_config.load(str(zero.dir))["hardware"]["resource"]
               if r.get("name") == "lora")
    with zero.quiet() as r:
        held = r.eval("__import__('moy_lora').owner()")
        if held:
            pytest.skip("the radio is held by %d" % held)
        rc = r.eval("__import__('moy_lora').open(%d)" % RADIO_PROBE_OWNER)
        if rc == 0:
            r.eval("__import__('moy_lora').close(%d)" % RADIO_PROBE_OWNER)
            return
        busy = r.eval(PIN_PULLS % (row["pins"]["busy"], row["pins"]["busy"]))
    assert rc == 0, "the radio does not open: %d%s" % (rc, (
        "; its BUSY line (GPIO %d) floats (%r with each pull): no chip drives it, so "
        "the radio module is not seated or not powered" % (row["pins"]["busy"], busy))
        if busy[0] != busy[1] else "; its BUSY line reads %r" % busy)


@needs("headless", "lua")
@check("lora")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_moy_mesh_s_window_on_the_page_reaches_its_service_on_the_board(zero, mirror, ssh, tmp_path):
    """Moy Mesh's service runs on the XIAO (device/zero_svc.py, #256): up at
    the board's start (its manifest asks for `autostart`; the bench copy
    adds it), holding the radio. The page opens Moy Mesh, its board names
    the app ('H'), so the page runs no service of its own, and the window's
    message crosses the live socket's channel 'm' to the service, which
    sends it on the radio and logs it in the app's prefs on the board. The
    page closed, the service runs on. What is held is the transmit and the
    service's own record; a second node's reception is the T-Deck's test
    below."""
    _needs_password(zero)
    _forget_consent(zero, ssh, MESH_ID)
    with zero.repl(clean=False) as r:
        dst = CARTS + "/moymesh.moy"
        _bench_over(zero, r, dst)
        r.mkdirs(dst)
        for f in sorted(os.listdir(MESH_CART)):
            data = (MESH_CART / f).read_bytes()
            if f == "manifest.json":
                m = json.loads(data)
                m["moybyte"]["permissions"].append("autostart")
                data = json.dumps(m).encode()
            r.write(dst + "/" + f, data)
        _service_switch(r, MESH_ID, True)
    # the board reset (the REPL's end): the pushed cart's service up at its
    # start, its radio opened once its node key is made
    for _ in range(12):
        time.sleep(5)
        info, budget, _log, owner, _said, _msgs = _svc_look(zero)
        if owner:
            break
    assert [i[0] for i in info] == ["moymesh"] and info[0][2] != 4, info
    assert owner == info[0][1], "the service holds the radio: owner %r; %r, the budget %r, " \
        "the OS log %r" % (owner, info, budget, _said)
    pid = info[0][1]
    idle = _mem(zero)
    print("moymesh on %s: %s, the budget %s; internal free %d largest %d, PSRAM free %d"
          % ((zero.name, info, budget) + idle))
    steps = sign_in(zero) + [
        {"waitFor": "window.__moyState().then(function (s) { return !!(s.svc && "
                    "s.svc.board.indexOf('moymesh') >= 0); })", "timeout": 120000},
        {"js": "WORKER.postMessage({t: 'open', cart: 'moymesh.moy'}), 1"},
        # its first run on the page asks (the card names the radio): Open
    ] + card_up("/LoRa/") + [
        {"js": "cv.focus(), 'focused'"}, {"key": "ArrowRight"}, {"wait": 300},
        {"key": "Enter"},
        {"waitFor": "window.__moyState().then(function (s) { return s.cart == 'Moy Mesh'; })",
         "timeout": 60000},
        {"wait": 3000}, {"key": "Enter"}, {"wait": 1500},
        {"key": "Enter"}, {"wait": 500}]        # the thread open, its field edited
    steps += [{"key": c} for c in MESH_TEXT]
    steps += [{"key": "Enter"}, {"wait": 5000}, {"js": MESH_SVC}]
    held = []
    with _fresh_browser(zero, tmp_path / "mesh") as b:
        out = b.run(steps, query="?dev=1&desktop=1")
        if _tagged(out, "MESH"):
            held.append(_mem(zero) + (zero.peek("__import__('moycore').svc_budget()[1]"),))
    got = _tagged(out, "MESH")
    assert got and got["svc"]["board"] == ["moymesh"], got
    assert got["devs"]["opens"] == 0, "the page opened no device of the board's: %s" % got
    assert "moymesh" not in got["svc"]["here"], "the page ran its own service: %s" % got
    assert got["svc"]["budget"] and got["svc"]["budget"][0] == 1024, got["svc"]
    assert MESH_TEXT in json.dumps(got["svc"]["rows"].get("moymesh_log")), \
        "the service's log reached the window's prefs: %s" % got["svc"]["rows"].keys()
    assert got["svc"]["msgs"][5] >= 1, "rows taken from the board: %s" % got["svc"]["msgs"]
    assert held, "the board was read with the page open"
    print("moymesh on %s with the page open: internal free %d largest %d, PSRAM free %d, "
          "the service's heap %d" % ((zero.name,) + held[0]))
    info, budget, log, owner, said, msgs = _svc_look(zero)
    assert [i[0] for i in info] == ["moymesh"] and info[0][2] != 4, \
        "the service runs on with the page closed: %s" % info
    assert info[0][1] == pid and len(said) == 1, \
        "the same service, never restarted: %s, %s" % (info, said)
    assert msgs[0] >= 1, "the window's message came up the socket: %s" % (msgs,)
    texts = [m.get("text") for m in (log or ()) if isinstance(m, dict)]
    print("moymesh on %s after the page: %s, the budget %s, the radio's owner %s, its log %s; "
          "the board's log %s; its messages up and down %s; the page's %s"
          % (zero.name, info, budget, owner, log, said, msgs, got["svc"]["msgs"]))
    assert owner == info[0][1], "the page's end left the service the radio: %r" % owner
    assert MESH_TEXT in texts, "the window's message reached the service: %s" % log


def _until(what, probe, secs, every=3.0):
    """`probe()` until it answers truthy, for `secs`: its answer."""
    end = time.monotonic() + secs
    while True:
        got = probe()
        if got or time.monotonic() > end:
            assert got, "%s, in %d s" % (what, secs)
            return got
        time.sleep(every)


def _dm(log, text, peer):
    """The record of log `log` whose text is `text` in the direct thread
    with `peer`, or None."""
    for m in log or ():
        if isinstance(m, dict) and m.get("text") == text and m.get("dm") == peer:
            return m
    return None


TERM = ("window.__moyState().then(function (s) { return '%s ' + JSON.stringify("
        "{term: s.term, live: s.live && {opens: s.live.opens, drops: s.live.drops}}); })")


@needs("headless")
def test_the_page_s_terminal_runs_the_board_s_shell(zero, mirror, tmp_path):
    """The page's Terminal runs the board's shell (on a Zero, over its live
    socket's terminal channel: native/moy_tty/moy_tty_live.c), and the
    board's internal RAM is read while the page holds it open."""
    _needs_password(zero)
    _needs_ssh(zero)
    shell = "ln => /\\$\\s*$/.test(ln)"
    steps = sign_in(zero) + [
        {"waitFor": "window.__moyState().then(function (s) { return !!(s.term && "
                    "s.term.some(%s)); })" % shell, "timeout": 60000},
    ] + [{"key": c} for c in "echo zero-$((6*7))"] + [
        {"key": "Enter"},
        {"waitFor": "window.__moyState().then(function (s) { return s.term.some("
                    "function (ln) { return ln.indexOf('zero-42') >= 0; }); })",
         "timeout": 30000},
    ] + [{"key": c} for c in "printf zz"] + [{"key": "Enter"}] + [
        {"key": c} for c in "help"] + [
        {"key": "Enter"},
        {"waitFor": "window.__moyState().then(function (s) { return s.term.some("
                    "function (ln) { return ln.indexOf('passwd') >= 0; }); })",
         "timeout": 30000},
        {"shot": "term"},
        {"js": TERM % "TERM"},
    ]
    out = _browse(zero, zero.url, steps, tmp_path / "term", query="?dev=1&desktop=1&cart=Terminal",
                  check=False)
    heap = None
    if _tagged(out, "TERM"):
        with zero.quiet() as r:
            r.run("import gc\ngc.collect()")
            info = r.eval("__import__('esp32').idf_heap_info(%d)" % Z.INTERNAL_HEAP)
            heap = Z.internal_heap(info) + (sum(x[3] for x in info if x),)
    got = _tagged(out, "TERM")
    assert got and any("zero-42" in ln for ln in got["term"]), out[-3000:]
    lines = [re.sub("\x1b\\[[0-9;?]*[a-zA-Z]", "", ln).rstrip() for ln in got["term"]]
    # printf's line without its newline ends with the mark, and the prompt is a line of its own
    assert "zz%" in lines, lines
    # help lists what this board serves: its role commands passwd and wifi,
    # never the console's it answers "not served here"
    listed = " ".join(lines[lines.index("The shell's commands (installed commands are in /bin):"):]).split()
    assert "passwd" in listed and "wifi" in listed, lines
    assert not {"cron", "python", "perm", "notify", "at"} & set(listed), lines
    assert heap is not None, "the board's RAM was not read with the Terminal open"
    zero.take("zero internal free terminal", heap[0] / 1024.0)
    zero.take("zero internal largest terminal", heap[1] / 1024.0)
    zero.take("zero internal low-water terminal", heap[2] / 1024.0)
    print("%s with the page and its Terminal open: internal %d free, %d largest, "
          "%d low-water; live socket %s" % (zero.name, heap[0], heap[1], heap[2], got["live"]))


# A host the page's Terminal signs in to over SSH (the board's own client,
# native/moy_ssh/moy_ssh_cli.c): `[-p PORT] USER@HOST` and its password.
SSH_TARGET = os.environ.get("MOYBYTE_SSH_TARGET")
SSH_TARGET_PASSWORD = os.environ.get("MOYBYTE_SSH_TARGET_PASSWORD")


@needs("headless")
@pytest.mark.skipif(not SSH_TARGET, reason="MOYBYTE_SSH_TARGET not set ([-p PORT] USER@HOST, "
                    "its password MOYBYTE_SSH_TARGET_PASSWORD)")
def test_the_page_s_terminal_signs_in_to_a_host_over_ssh(zero, mirror, tmp_path):
    """The page's Terminal runs `ssh` to another host: its password asked
    unseen, the remote's shell answers a command typed after its banner,
    and a second one after that, and `exit` ends the session."""
    _needs_password(zero)
    _needs_ssh(zero)
    shell = "ln => /\\$\\s*$/.test(ln)"
    has = ("window.__moyState().then(function (s) { return s.term.some("
           "function (ln) { return ln.indexOf(%s) >= 0; }); })")
    steps = sign_in(zero) + [
        {"waitFor": "window.__moyState().then(function (s) { return !!(s.term && "
                    "s.term.some(%s)); })" % shell, "timeout": 60000},
    ] + [{"key": c} for c in "ssh " + SSH_TARGET] + [
        {"key": "Enter"},
        {"waitFor": has % json.dumps("assword"), "timeout": 60000},
    ] + [{"key": c} for c in SSH_TARGET_PASSWORD or ""] + [
        {"key": "Enter"}, {"wait": 8000}, {"js": TERM % "BANNER"},
    ] + [{"key": c} for c in "echo ssh-$((6*7))"] + [
        {"key": "Enter"},
        {"waitFor": has % json.dumps("ssh-42"), "timeout": 30000},
    ] + [{"key": c} for c in "echo again-$((6*8))"] + [
        {"key": "Enter"},
        {"waitFor": has % json.dumps("again-48"), "timeout": 30000},
        {"js": TERM % "TERM"},
    ] + [{"key": c} for c in "exit"] + [
        {"key": "Enter"},
        {"waitFor": has % json.dumps("[ssh:"), "timeout": 30000},
    ]
    log = []
    out = _browse(zero, zero.url, steps, tmp_path / "ssh",
                  query="?dev=1&desktop=1&cart=Terminal", check=False,
                  on_line=lambda _l: log.extend(_board_lines(zero)))
    banner = _tagged(out, "BANNER")
    shown = [ln for ln in (banner or {}).get("term", []) if ln.strip()]
    print("%s: after the sign-in: %s" % (zero.name, shown[-12:]))
    assert banner and not any("[ssh:" in ln for ln in shown), \
        "the session ended at its start: %s" % (shown[-12:],)
    got = _tagged(out, "TERM")
    assert got and any("again-48" in ln for ln in got["term"]), \
        "the remote never answered: %s; the board said %s" % (
            (got or banner or {}).get("term", [])[-20:], log[-40:])


# The Terminal's window closed by its strip's X, the rightmost button
# (runtime/wm/wm_strip.py): a press and a release there.
CLOSE_TERMINAL = (
    "window.__moyState().then(function (s) { var w = s.wins.terminal, "
    "x = w[0] + w[2] - Math.round(w[4] / 2), y = w[1] + Math.round(w[4] / 2); "
    "send({type: 'down', x: x, y: y, mods: 0}); return new Promise(function (ok) { "
    "setTimeout(function () { send({type: 'up'}); ok('X ' + JSON.stringify([x, y])); }, 80); "
    "}); })")


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_closed_terminal_lets_ssh_in_while_the_page_stays(zero, mirror, ssh, tmp_path):
    """The page's Terminal closed and the page left open: the board's face
    ends with it (runtime/apps/terminal_app.py, THE BOARD'S SHELL), so an
    SSH session gets the shell at once, the live socket still up."""
    shell = "ln => /\\$\\s*$/.test(ln)"
    steps = sign_in(zero) + [
        {"waitFor": "window.__moyState().then(function (s) { return !!(s.term && "
                    "s.term.some(%s)); })" % shell, "timeout": 60000},
        {"js": CLOSE_TERMINAL},
        {"waitFor": "window.__moyState().then(function (s) { return (s.order || [])"
                    ".indexOf('terminal') < 0; })", "timeout": 10000},
        {"wait": 2000},
        {"js": TERM % "CLOSED"},
    ]
    out = _browse(zero, zero.url, steps, tmp_path / "closed",
                  query="?dev=1&desktop=1&cart=Terminal", check=False)
    ran = ssh.run("echo ssh-$((6*7))", timeout=60) if _tagged(out, "CLOSED") else None
    out += zero.browser().run([{"js": TERM % "STAYED"}], check=False)
    assert ran is not None, out[-3000:]
    assert ran[0] == 0 and b"ssh-42" in ran[1], (ran, out[-3000:])
    got = _tagged(out, "STAYED")
    assert got and got["live"], "the page's live socket after SSH ran: %s" % got


# -- the fast console (native/moy_net/moy_net.h, HTTPS on demand) -------------------------


def _door_open(zero):
    """POST /tls until the door listens: False where the board has none."""
    if "tls" not in json.loads(_get(zero.url + "/sync")[0]):
        return False
    for _ in range(100):
        req = urllib.request.Request(zero.url + "/tls", data=b"", method="POST")
        with urllib.request.urlopen(req, timeout=10) as r:
            if json.loads(r.read()).get("tls") == 2:
                return True
        time.sleep(0.2)
    raise AssertionError("the door did not open")


def _door_listens(zero):
    import socket
    try:
        socket.create_connection((zero.url.split("//")[1], 443), timeout=3).close()
        return True
    except OSError:
        return False


# What the Terminal says where the board refuses it behind the secure door
# (native/moy_sh/moy_sh_link.c, MOY_SH_LINK_LOW).
FAST_TERM_LOW = "Not enough memory for the Terminal over the fast console"


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_fast_console_runs_through_the_secure_door(zero, mirror, tmp_path):
    """On a board with the secure door, the console over https: from a reset
    board, the door opened, the page paired on its own origin, booted,
    reloaded, its Terminal running the board's shell over the wss live
    socket, and the board's internal RAM read while the page holds it; then
    the page gone, the door closes itself and its RAM comes back. The page's
    pack comes from this machine's http mirror, which headless Chrome fetches
    from an https page and Safari would not (the C3 README).

    The largest block may come back split once: an access point renews its
    group key by the clock (every hour, on many), and the Wi-Fi driver keeps
    the new one, 184 bytes, where the heap had room at that moment, which
    under a page's TLS is the middle of it. A second round starts from a
    reset board with that key taken at its start."""
    _needs_password(zero)
    _needs_ssh(zero)
    for left in (1, 0):
        try:
            before, after = _fast_round(zero, tmp_path / ("fast%d" % left))
        except Exception:
            zero.restart()              # the door and its sessions are no later test's
            raise
        assert after[0] >= before[0] - 1024, (before, after)
        if after[1] >= before[1] - 4096:
            return
        assert left, "split twice: %s" % ((before, after),)
        print("%s: %d the largest block where it was %d: once more, for a group key renewed "
              "under the page" % (zero.name, after[1], before[1]))


def _fast_round(zero, out_dir):
    """The secure door's check from a reset to the door closed again: the
    internal heap (`Zero.look`'s "idf") before and after."""
    zero.restart()
    before = zero.look()["idf"]
    if not _door_open(zero):
        pytest.skip("%s has no secure door" % zero.name)
    base = "https://" + zero.url.split("//")[1]
    shell = "ln => /\\$\\s*$/.test(ln)"
    low = "ln => ln.indexOf('%s') >= 0" % FAST_TERM_LOW
    first = sign_in(zero) + [
        {"waitFor": BOOTED, "timeout": 120000},
        *RELOAD,
        {"waitFor": BOOTED, "timeout": 120000},
        {"waitFor": "window.__moyState().then(function (s) { return !!(s.term && "
                    "s.term.some(function (ln) { return (%s)(ln) || (%s)(ln); })); })"
                    % (shell, low), "timeout": 60000},
        {"js": "window.__moyState().then(function (s) { return 'LOW ' + "
               "s.term.some(%s); })" % low, "timeout": 10000},
    ]
    # a face refused while the boot's burst held the heap may open once it is
    # over: Enter asks again (on a prompt, it is a new prompt), and the answer
    # is a prompt or the refusal once more
    asks = "s.term.filter(%s).length"
    again = [
        {"js": "window.__moyState().then(function (s) { window.__low = %s; return 1; })" % (asks % low)},
        {"key": "Enter"},
        {"waitFor": "window.__moyState().then(function (s) { return %s > window.__low || "
                    "(%s)(s.term[s.term.length - 1] || s.term[s.term.length - 2] || ''); })"
                    % (asks % low, shell), "timeout": 30000},
        {"js": "window.__moyState().then(function (s) { return 'OPEN ' + (%s <= window.__low); })"
               % (asks % low)},
    ]
    runs = [{"key": c} for c in "echo fast-$((6*7))"] + [
        {"key": "Enter"},
        {"waitFor": "window.__moyState().then(function (s) { return s.term.some("
                    "function (ln) { return ln.indexOf('fast-42') >= 0; }); })",
         "timeout": 30000}]
    held_js = [
        {"wait": 5000},
        {"js": "'FAST ' + JSON.stringify({https: location.protocol == 'https:', "
               "boot: window.moyBoot || null})"},
        {"js": REQS % "HELD"},
    ]
    held = None
    with _fresh_browser(zero, out_dir, "--ignore-certificate-errors") as b:
        out = b.run(first, base=base, query="?dev=1&desktop=1&cart=Terminal", check=False)
        refused = _tagged(out, "LOW")
        assert refused is not None, "the page stopped answering:\n" + out[-3000:]
        opened = _tagged(b.run(([{"wait": 20000}] if refused else []) + again), "OPEN")
        assert opened or refused, "the Terminal closed again behind the secure door"
        out += b.run((runs if opened else []) + held_js)
        if _tagged(out, "HELD"):
            held = zero.look()["idf"]
    fast, reqs = _tagged(out, "FAST"), _tagged(out, "HELD")
    took = [float(v) for v in re.findall(r"waitFor -> (\d+)", out)]
    assert fast and fast["https"] and reqs and held is not None, out[-3000:]
    # A probe of port 443 is a connection, which starts the grace again: one
    # probe, once the grace from the browser's end is over.
    time.sleep(MOY_TLS_IDLE_S + 10)
    assert not _door_listens(zero), "the door did not close after its grace"
    after = zero.look()["idf"]
    zero.take("zero page reload boot fast", took[1], took[1:2])
    zero.take("zero internal free fast", held[0] / 1024.0)
    zero.take("zero internal largest fast", held[1] / 1024.0)
    zero.take("zero internal low-water fast", held[2] / 1024.0)
    print("%s over https: reload boot %.0f ms; internal %d free, %d largest, %d low-water "
          "with the page and its Terminal held (%d, %d before the door); %d free, %d largest "
          "after the door closed; page %s; the Terminal at the boot %s" % (
              zero.name, took[1], held[0], held[1], held[2], before[0], before[1], after[0],
              after[1], reqs, "opened" if not refused else "refused for the heap, %s 20 s later"
              % ("opened" if opened else "and again")))
    return before, after


# -- the board's Wi-Fi from its page -------------------------------------------------------


# What `look` runs at the REPL: a collect, the Python heap's own account, the
# C side's heap by region, the modules imported.
LOOK = ("import gc, sys, micropython, esp32\ngc.collect()\nmicropython.mem_info()\n"
        "print('IDF', esp32.idf_heap_info(%d))\nprint('MODS', sorted(sys.modules))\n"
        "print('PYALL', gc.mem_free() + gc.mem_alloc())\n" % Z.INTERNAL_HEAP) + Z.OWNED
WRONG_PASSWORD = "not-the-bench-password"
BENCH_WIFI_PASSWORD = "bench-only-never-joined"    # saved beside a network no test joins
# The weakest the board's network and another saved one may be heard at for
# the Wi-Fi panel's check to move the board between them: at -85 dBm the bench's second network is missing from one
# scan in four and a join there can end "no answer" or with a handshake
# timeout, which the panel reports truthfully as "Still on ...".
MOVE_RSSI = -75

# What `_heard` runs at the REPL: its scans, each network's strongest reading.
_HEARD = """
import time, moy_net
best = {}
for _ in range(%d):
    t0 = time.ticks_ms()
    got = None
    while got is None and time.ticks_diff(time.ticks_ms(), t0) < 12000:
        try:
            got = moy_net.wifi_scan(False)
        except OSError:
            break
        time.sleep_ms(100)
    for s, rssi, _auth in got or ():
        s = s.decode() if isinstance(s, bytes) else s
        if s and rssi > best.get(s, -999):
            best[s] = rssi
print(repr(best))
"""


def _heard(z, scans=3):
    """{ssid: the strongest RSSI of `scans` scans} the board's radio hears,
    scanned with the host's loop stopped (`quiet`)."""
    with z.quiet() as r:
        out = r.run(_HEARD % scans, timeout=60)
    return ast.literal_eval(out.strip().splitlines()[-1])


def _wifi_browse(z, base, steps, out, secrets, strict=False):
    """The suite's browser with the console's Settings -> Wi-Fi open first,
    then `steps` (`base` None: the steps go on on the panel as the last
    left it), every one of `secrets` (the bench passwords) scrubbed from
    what it prints, which is all of it: a walk that went wrong went wrong
    at its first step that differs, not in its last lines. `strict`: every
    wait of `steps` must come true (a walk whose waits may run out, as
    over a row a scan may lose, is not)."""
    from test_web_zero_wifi_e2e import _panel
    import web_e2e
    if base is not None:
        steps = (sign_in(z) + [{"wait": 2000}] + web_e2e.menu_pick("Settings")
                 + web_e2e.settings_row("wifi")
                 + [_panel("p.nets.length > 0 && p.focus", 60000)] + steps)
    text = z.browser().run(steps, base=base, query="?handheld=1&dev=1" if base else None,
                           out=out, check=False, timeout=900, quiet=True, strict=strict)
    for pw in secrets:
        if pw:
            text = text.replace(pw, "***")
    print(text)
    first = text.find("STEP FAILED")
    assert first < 0, "the walk's first step that failed:\n" + text[first:first + 600]
    assert "BATCH END 0" in text, text[-3000:]
    return text


def _where(url):
    """The board's page at `url` (its .local name), as an address this
    machine reaches: the name resolved here."""
    import socket
    import urllib.parse
    u = urllib.parse.urlsplit(url)
    ip = socket.gethostbyname(u.hostname)
    return "http://%s%s" % (ip, ":%d" % u.port if u.port else "")


def _forget_only(ssid):
    """Steps that forget network `ssid` from the panel by keys, or press
    nothing. The panel's Forget names the row its cursor last stood on, and a
    walk down to it ends on the last row heard, so Enter is sent only while
    the focus is Forget and that row is `ssid`: another saved network there,
    the board's own, would be the one forgotten. The js step's value is
    "FORGET sent", or "FORGET withheld" and what the panel showed."""
    from test_web_zero_wifi_e2e import _focus
    press = ("(function () { return window.__moyState().then(function (s) { "
             "var p = s.wifi_panel || {}, n = p.nets || []; "
             "if (p.focus != 'forget' || n[n.length - 1] != %s) "
             "return 'FORGET withheld ' + JSON.stringify([p.focus, n.length]); "
             "send({type: 'kd', code: 13, mods: 0}); "
             "setTimeout(function () { send({type: 'ku', code: 13, mods: 0}); }, 120); "
             "return 'FORGET sent'; }); })()" % json.dumps(ssid))
    return _focus(ssid=ssid) + _focus("forget") + [{"wait": 400}, {"js": press}, {"wait": 400}]


def _when(cond, then, tag):
    """A js step that runs `then` (js) only while the Wi-Fi panel's state
    `p` makes `cond` true: "<tag> sent", or "<tag> withheld" and the
    panel's focus, pick and card."""
    return {"js": "(function () { return window.__moyState().then(function (s) { "
                  "var p = s.wifi_panel || {}; p.nets = p.nets || []; "
                  "if (!(%s)) return '%s withheld ' + JSON.stringify([p.focus, p.pick, p.card]); "
                  "%s; return '%s sent'; }); })()" % (cond, tag, then, tag)}


def _press(code):
    return ("send({type: 'kd', code: %d, mods: 0}); setTimeout(function () { "
            "send({type: 'ku', code: %d, mods: 0}); }, 120)" % (code, code))


def _save_only(ssid, password):
    """Steps that save network `ssid` under `password` from the panel by
    keys, without a join, or press nothing more once the panel stops
    showing it: each key goes only while its row, its password field or
    its question is up. A neighbour's network comes and goes from a scan,
    and a key sent after it went lands on the row that took its place."""
    from test_web_zero_wifi_e2e import _asking, _focus, _panel
    row = "p.nets.indexOf(%s) >= 0 && p.focus == 'net' + p.nets.indexOf(%s) + '/join'" % (
        json.dumps(ssid), json.dumps(ssid))
    pick = _asking(ssid)
    card = "p.card && p.card[0] == 'switch_save'"
    return (_focus(ssid=ssid)
            + [_when(row, _press(13), "SAVE"), {"wait": 400}, _panel(pick, 5000),
               _when(pick, "send({type: 'paste', text: %s})" % json.dumps(password), "SAVE"),
               {"wait": 400}, _when(pick, _press(13), "SAVE"), {"wait": 400},
               _panel(card, 5000), _when(card, _press(273), "SAVE"), {"wait": 400},
               _when(card, _press(13), "SAVE"), {"wait": 400}])


def _wifi_put_back(zero, on, secs=90):
    """`zero` back as the Wi-Fi check found it, whatever a move left: its
    wifi.json as it was before the module (the saved networks and their
    order, the first the one it prefers) and its station on `on`, joined
    through the board's own backend (page_wifi.PageWifi's `join`, stepped
    here with the host's loop stopped). A check after this one then starts
    on the network the bench serves it on, not a repeater a failed move left
    it on. Prints no password."""
    doc = zero.before_files.get(STORE + "/wifi.json")
    with zero.quiet() as r:
        if doc is not None and r.read(STORE + "/wifi.json") != doc:
            r.write(STORE + "/wifi.json", doc)
        said = r.run(
            "import zero_host, time\n"
            "w = zero_host.make_wifi('t')\n"
            "ok, msg = w.request({'action': 'join', 'ssid': %r})\n"
            "end = time.ticks_add(time.ticks_ms(), %d)\n"
            "while w._sw is not None and time.ticks_diff(end, time.ticks_ms()) > 0:\n"
            "    w.step() or time.sleep_ms(50)\n"
            "print('PUTBACK', msg, w.link()[1])" % (on, secs * 1000), timeout=secs + 30)
    return said.split("PUTBACK", 1)[-1].strip()


@needs("headless")
def test_the_page_manages_the_boards_wifi(zero, mirror, tmp_path):
    """From the console's own Wi-Fi panel on the board's page: a network
    forgotten and saved (nothing dropped), never the one the board is on;
    and, where another saved network and the board's own are both heard at
    MOVE_RSSI or better (the radio's own scan, `_heard`), a move to it with
    a wrong password (the board comes back and the page says so), a move to
    it that works, and a move back. The passwords are the board's own saved
    ones, read over the cable and never printed."""
    from test_web_zero_wifi_e2e import _say
    _needs_password(zero)
    saved = networks(zero.before_files.get(STORE + "/wifi.json"))
    assert saved, "%s has no saved network" % zero.name
    secrets = list(saved.values()) + [WRONG_PASSWORD]
    look = _tagged(_wifi_browse(zero, zero.url, [_say("LOOK")], tmp_path / "look", secrets),
                   "LOOK")
    on = look["w"][1]
    hide(*look["p"]["nets"], what="<network>")
    assert look["w"][0] and on in saved, "the page's station says %s" % (look["w"],)
    heard = _heard(zero)
    print("%s on %s; saved networks heard: %s" % (
        zero.name, on, {s: heard.get(s) for s in saved}))
    try:
        _manage_and_move(zero, tmp_path, look, on, saved, secrets, heard)
    finally:
        print("%s put back: %s" % (zero.name, _wifi_put_back(zero, on)))


def _forget_and_save(zero, tmp_path, look, on, saved, secrets):
    """The Wi-Fi check's forget and save by keys; None, or why no key was
    pressed (the moves are checked either way)."""
    from test_web_zero_wifi_e2e import _panel, _say
    gone, known = ("p.known.indexOf(%s) " + c + " && !p.card" for c in ("< 0", ">= 0"))

    # Forget and Save by keys, on the last network heard (the row the keys
    # reach Forget from, _forget_only), never the one the board is on: a
    # saved one forgotten and saved again under its own password, any other
    # saved under a bench password and forgotten.
    z = look["p"]["nets"][-1]
    if z == on:
        return "it hears its own network last, and the keys reach Forget from no other row"
    if z in saved:
        steps = (_forget_only(z) + [_panel(gone % json.dumps(z)), {"wait": 1500}, _say("FORGOT")]
                 + _save_only(z, saved[z])
                 + [_panel(known % json.dumps(z)), {"wait": 1500}, _say("SAVED")])
    else:
        secrets.append(BENCH_WIFI_PASSWORD)
        steps = (_save_only(z, BENCH_WIFI_PASSWORD)
                 + [_panel(known % json.dumps(z)), {"wait": 1500}, _say("SAVED")]
                 + _forget_only(z)
                 + [_panel(gone % json.dumps(z)), {"wait": 1500}, _say("FORGOT")])
    out = _wifi_browse(zero, zero.url, steps, tmp_path / "manage", secrets)
    withheld = None
    if "SAVE withheld" in out:
        card = _tagged(out, "SAVE withheld")[2]
        if card and card[0] == "switch":
            # an open network: the panel asks no password and its question has no Save
            withheld = "%s asks no password, so the panel saves none for it" % z
        else:
            withheld = "the scan lost %s before the keys saved it" % z
        if z in saved:
            with zero.quiet() as r:
                r.run("import zero_host\nzero_host.make_wifi('t').request({'action': 'add', "
                      "'ssid': %r, 'password': %r})" % (z, str(saved[z])))
    elif "FORGET withheld" in out:
        withheld = "the scan moved under the panel and Forget no longer named %s" % z
    else:
        forgot, saved_again = _tagged(out, "FORGOT"), _tagged(out, "SAVED")
        assert z not in forgot["p"]["known"], forgot["p"]["known"]
        assert forgot["w"][:2] == [True, on], "forgetting dropped the network: %s" % (
            forgot["w"],)
        assert z in saved_again["p"]["known"], saved_again["p"]["known"]
        assert saved_again["w"][:2] == [True, on], saved_again["w"]
    return withheld


def _manage_and_move(zero, tmp_path, look, on, saved, secrets, heard):
    """The Wi-Fi check's forget, save and moves (test_the_page_manages_the_boards_wifi)."""
    from test_web_zero_wifi_e2e import _ENTER_NOW, _at_sight, _move, _panel, _say
    known = "p.known.indexOf(%s) >= 0 && !p.card"
    withheld = _forget_and_save(zero, tmp_path, look, on, saved, secrets)

    # The moves: to the strongest other saved network, where it and the one
    # the board is on are both heard at MOVE_RSSI or better. It is unsaved
    # first through the same backend (PageWifi's forget), so the panel asks
    # its password.
    others = sorted((s for s in saved if s != on and s in look["p"]["nets"]
                     and heard.get(s, -999) >= MOVE_RSSI), key=lambda s: -heard[s])
    if not others or heard.get(on, -999) < MOVE_RSSI:
        if withheld:
            pytest.skip("%s: %s: nothing pressed, and no network to move to" % (zero.name,
                                                                              withheld))
        print("%s: no saved network to move between at %d dBm or better: saved and "
              "forgotten only" % (zero.name, MOVE_RSSI))
        return
    x = others[0]
    with zero.quiet() as r:
        assert "forgotten" in r.run("import zero_host\nprint(zero_host.make_wifi('t')"
                                    ".request({'action': 'forget', 'ssid': %r}))" % x)
    # Each walk is a batch of its own on the one page, every wait of it
    # held to: a wait that runs out ends the check there, with the step
    # named, before the next walk's keys reach a panel that is not where
    # they expect it. The failed move's card is answered the moment the
    # state shows it (the state shows a card once a key can answer it).
    out = _wifi_browse(
        zero, zero.url,
        _move(x, WRONG_PASSWORD, 2)
        + [_at_sight("p.card && p.card[0] == 'tell'", _ENTER_NOW, "FAILED", 90000),
           _panel("!p.card", 5000)],
        tmp_path / "refused", secrets, strict=True)
    failed = _tagged(out, "FAILED")
    assert failed["p"]["card"] == ["tell", "Still on %s" % on], failed
    assert failed["w"][:2] == [True, on], failed["w"]
    out = _wifi_browse(
        zero, None,
        _move(x, saved[x], 1) + [_panel(known % json.dumps(x)), {"wait": 1500}, _say("RESAVED")],
        tmp_path / "save", secrets, strict=True)
    resaved = _tagged(out, "RESAVED")
    assert x in resaved["p"]["known"] and resaved["w"][:2] == [True, on], resaved
    out = _wifi_browse(
        zero, None,
        _move(x, None, 1, card="switch")
        + [{"waitFor": "window.__moyState().then(s => (window.__moyLinkCard && "
                       "window.__moyLinkCard.go) || (s.wifi_panel && "
                       "!s.wifi_panel.joining && s.wifi && s.wifi[1] == %s))"
                       % json.dumps(x), "timeout": 90000},
           {"wait": 1000}, _say("MOVED")],
        tmp_path / "move", secrets, strict=True)
    moved = _tagged(out, "MOVED")
    card = moved["link"]
    if card and card.get("go"):
        # This page lost the board, by design: it is where the card says.
        assert card["head"] == "the console moved to %s" % x, card
        assert card["bad"] is False, card
        base = _where(card["go"])
    else:
        assert moved["w"][:2] == [True, x], moved
        base = zero.url
    print("%s moved to %s (%s)" % (zero.name, x, "the page lost it" if base != zero.url
                                   else "the page still reaches it"))
    back = (_move(on, None, 1, card="switch")
            + [{"waitFor": "window.__moyState().then(s => (window.__moyLinkCard && "
                           "window.__moyLinkCard.go) || (s.wifi_panel && "
                           "!s.wifi_panel.joining && s.wifi && s.wifi[1] == %s))"
                           % json.dumps(on), "timeout": 90000},
               {"wait": 1000}, _say("BACK")])
    out = _wifi_browse(zero, base, back, tmp_path / "back", secrets, strict=True)
    back = _tagged(out, "BACK")
    if not (back["link"] or {}).get("go"):
        assert back["w"][:2] == [True, on], back
    # ...and it answers where it served at the start.
    for _ in range(30):
        try:
            _get(zero.served_at + "/sync", timeout=5)
            break
        except OSError:
            time.sleep(2)
    else:
        pytest.fail("%s does not answer at %s after the move back" % (zero.name, zero.served_at))
    if withheld:
        pytest.skip("%s: %s: nothing pressed there (the moves passed)" % (zero.name, withheld))


# -- the terminal over SSH ------------------------------------------------------------------


# The bench folder of the SSH tests, in the folder a session starts in (the
# store's files), and what a pipe holds in memory before its stream goes on
# in a file of the store: 4 KB on a board without PSRAM, 1 MB with
# (native/moy_sh/moy_sh_sys.c, MOY_SH_PIPE_MEM and SPILL).
BENCH = "zbench"
PIPE_MEM = {"c3_zero": 4 * 1024, "xiao_zero": 1024 * 1024}


def _host(z):
    return z.url.split("//", 1)[1].split("/", 1)[0].split(":", 1)[0]


@pytest.fixture(scope="module")
def ssh(zero, tmp_path_factory):
    """The board's shell over SSH with the suite's password; the bench
    folder made empty for each test and removed after it (`_bench`)."""
    _needs_password(zero)
    if not (_ssh_banner(zero) or "").startswith("SSH-2.0"):
        _needs_ssh(zero)
    assert (_ssh_banner(zero) or "").startswith("SSH-2.0"), \
        "SSH does not answer a board with a password"
    return Z.Ssh(_host(zero), zero.password, str(tmp_path_factory.mktemp("ssh")))


@contextlib.contextmanager
def _bench(ssh):
    ssh.run("rm -r %s; mkdir %s" % (BENCH, BENCH))
    try:
        yield
    finally:
        ssh.run("rm -r %s" % BENCH)


def _text_file(n, tag="line"):
    """`n` bytes of numbered lines of text."""
    out, i = b"", 0
    while len(out) < n:
        out += b"%s %05d of the zero bench file\n" % (tag.encode(), i)
        i += 1
    return out[:n - 1] + b"\n"


def _session(ssh, z):
    """A terminal session at its prompt, and the board's internal free RAM
    `free` reads in it."""
    t = ssh.term()
    assert t.expect(rb"\$ $", timeout=30), "no prompt over SSH: %r" % t.since(0)[-300:]
    return t, _free_live(t)


def _free_live(t):
    got = Z.free_internal((t.command("free") or b"").decode(errors="replace"))
    return got[2] if got else None


def _still_up(z, t):
    """The session answers a command, and the board its page's /sync."""
    said = t.command("echo still-here")
    assert t.alive() and said is not None and b"still-here" in said, \
        "the SSH session did not stay up: %r" % t.since(0)[-500:]
    assert json.loads(_get(z.url + "/sync")[0]).get("sync") == 1, "the board left the network"


def _heap(z, label):
    """The board's internal RAM, free and its largest block, read over the
    cable with its host's loop stopped and its heap collected (`look`, no
    reset): (free, largest) bytes."""
    free, big, _low = z.look()["idf"]
    print("%s %s: internal RAM free %.1f KB, largest block %.1f KB"
          % (z.name, label, free / 1024.0, big / 1024.0))
    return free, big


def _editor(t, line, keys, timeout=20.0):
    """`line` (an editor on a file) typed, then `keys` once its screen is
    up: None once it is back at the prompt, else what it said instead."""
    at = t.mark()
    t.send(line.encode() + b"\r")
    up = t.expect(rb"\x1b\[\?1049h|\$ $", at, timeout)
    if up is None or up.group(0) != b"\x1b[?1049h":
        return re.sub(rb"\x1b\[[0-9;?]*[A-Za-z]", b"", t.since(at)).decode(errors="replace")
    t.expect(rb"\x1b\[\?25h", at, timeout)    # its first screen drawn: the cursor shown
    for k in keys:
        t.send(k, 0.3)
    back = t.expect(rb"\x1b\[\?1049l[^\r\n]*\$ $", at, timeout)
    return None if back else "did not come back to the prompt: %r" % t.since(at)[-300:]


EDITS = (
    # (the editor's line, the keys typed into it, what the file holds after
    # from what it held: None, a new file)
    ("edit %s/new_edit.txt", (b"hello edit\r", b"\x13", b"\x18"), lambda old: b"hello edit\n"),
    ("vi %s/new_vi.txt", (b"ihello vi\r\x1b", b":wq\r"), lambda old: b"hello vi\n"),
    ("edit %s/big.txt", (b"EDIT\r", b"\x13", b"\x18"), lambda old: b"EDIT\n" + old),
    ("vi %s/big.txt", (b"gg", b"OTOP\x1b", b":wq\r"), lambda old: b"TOP\n" + old),
)


@needs("headless")
def test_wifi_join_asks_at_the_ssh_prompt_and_a_no_stays(zero, ssh):
    """`wifi join` of another network asks as the session's prompt; two on
    one line are two questions, and after a no to each the board is on the
    network it was on, the session up."""
    t = ssh.term()
    try:
        assert t.expect(rb"\$ $", timeout=30), "no prompt over SSH: %r" % t.since(0)[-300:]
        at = t.mark()
        t.send(b"wifi join no-such-net-1; wifi join no-such-net-2\r")
        for n in (b"1", b"2"):
            assert t.expect(rb"Leave .* for no-such-net-" + n + rb"\? \[y/N\] $", at, 30), t.since(at)[-300:]
            at = t.mark()
            t.send(b"n\r")
        assert t.expect(rb"\$ $", at, 30), t.since(at)[-300:]
        _still_up(zero, t)
    finally:
        t.close()


@needs("headless")
def test_edit_and_vi_save_what_was_typed_over_ssh(zero, ssh):
    """`edit` and `vi` over SSH, each on a new file and on a ~20 KB one:
    text typed in, saved, the editor quit, and the file holds what was
    typed (its md5sum, read in the same session: a second session would
    end this one). The session stays up throughout and the board on the
    network;
    its internal RAM is read in the session before and after, and over the
    cable once it ends."""
    big = _text_file(20 * 1024)
    failed = []
    with _bench(ssh):
        assert ssh.run("cat > %s/big.txt" % BENCH, stdin=big)[0] == 0
        t, free0 = _session(ssh, zero)
        try:
            held = big
            for line, keys, want in EDITS:
                line = line % BENCH
                path = line.split()[1]
                said = _editor(t, line, keys)
                if said is not None:
                    failed.append("%s: %s" % (line, said.strip()[-200:]))
                    continue
                expect = want(held if path.endswith("big.txt") else None)
                sums = t.command("md5sum %s; wc -c %s" % (path, path)) or b""
                if hashlib.md5(expect).hexdigest().encode() not in sums:
                    failed.append("%s: the file is not what was typed (%d bytes "
                                  "expected): %r" % (line, len(expect), sums[-200:]))
                elif path.endswith("big.txt"):
                    held = expect
            free1 = _free_live(t)
            _still_up(zero, t)
        finally:
            t.close()
    print("%s: internal RAM free in the session %s -> %s; failed: %s"
          % (zero.name, free0, free1, failed))
    _heap(zero, "after edit and vi")
    assert not failed, "\n".join(failed)


@needs("headless")
def test_a_pipe_carries_a_stream_past_its_memory_whole(zero, ssh):
    """`cat ... | wc -c` counts a stream whole under the pipe's memory and
    past it, where the stream goes on in a file of the store that goes at
    the pipe's last close, in a command and in a terminal session alike. The
    stream is one file `cat` names as often as it takes, so a 1 MB pipe needs
    no 1 MB file in the store."""
    mem = PIPE_MEM[zero.name]
    part = _text_file(min(mem - 1024, 32 * 1024))
    under = max(1, (mem - 1024) // len(part))
    over = mem // len(part) + 1
    cat = lambda n: "cat" + (" %s/part.txt" % BENCH) * n  # noqa: E731
    with _bench(ssh):
        assert ssh.run("cat > %s/part.txt" % BENCH, stdin=part)[0] == 0
        for n in (under, over):
            rc, out, err = ssh.run("%s | wc -c" % cat(n))
            assert (rc, out.strip(), err) == (0, str(len(part) * n).encode(), b""), \
                (n, rc, out, err)
        print("%s: %d bytes through a pipe holding %d in memory" % (zero.name, len(part) * over, mem))
        t, free0 = _session(ssh, zero)
        try:
            said = t.command("%s | wc -c" % cat(over))
            assert said is not None and said.strip() == str(len(part) * over).encode(), said
            free1 = _free_live(t)
            _still_up(zero, t)
        finally:
            t.close()
        _rc, left, _e = ssh.run("ls -a /; ls -a /etc")
        assert b"pipes" not in left, "a spill was left: %r" % left
    print("%s: internal RAM free in the session %s -> %s" % (zero.name, free0, free1))
    _heap(zero, "after the pipes")


DEEP = 10            # folders, one inside the next
PER_LEVEL = 3        # files in each


@needs("headless")
def test_find_du_and_rm_walk_a_deep_folder(zero, ssh):
    """A folder ten deep with three files in each, and at the bottom a file
    with a user's own `.bak` beside it, a file like any other:
    `find` names every file and finds one by name, `du -s` counts them,
    `rm -r` takes it all, and the session stays up."""
    with _bench(ssh):
        make = ("d=%s/deep; mkdir $d; for i in %s; do d=$d/d$i; mkdir $d; "
                "for j in %s; do echo level $i file $j > $d/f${i}_$j.txt; done; done; "
                "echo note > $d/notes.txt; echo older > $d/notes.txt.bak"
                % (BENCH, " ".join(str(i) for i in range(1, DEEP + 1)),
                   " ".join(str(j) for j in range(1, PER_LEVEL + 1))))
        rc, _out, err = ssh.run(make)
        assert rc == 0, err
        t, free0 = _session(ssh, zero)
        try:
            files = t.command("find %s/deep -type f | wc -l" % BENCH)
            assert files is not None and files.strip() == str(DEEP * PER_LEVEL + 2).encode(), \
                files
            one = t.command("find %s/deep -name 'f7_2.txt'" % BENCH)
            assert one is not None and one.strip().endswith(b"/d7/f7_2.txt"), one
            du = t.command("du -s %s/deep" % BENCH)
            assert du is not None and re.match(rb"\s*\d+\s+\S*deep", du.strip()), du
            gone = t.command("rm -r %s/deep; echo rc=$?; ls %s" % (BENCH, BENCH))
            assert gone is not None and b"rc=0" in gone and b"deep" not in gone, gone
            free1 = _free_live(t)
            _still_up(zero, t)
        finally:
            t.close()
    print("%s: find/du/rm over %d files %d deep; internal RAM free %s -> %s"
          % (zero.name, DEEP * PER_LEVEL, DEEP, free0, free1))


@needs("headless")
def test_cat_of_a_64_kb_file_arrives_whole(zero, ssh):
    """64 KB of bytes over an exec arrive as they are, and 64 KB of text
    reaches a terminal session to its last line, which stays up."""
    data = os.urandom(64 * 1024)
    text = _text_file(64 * 1024, tag="row")
    last = text.rstrip(b"\n").rsplit(b"\n", 1)[-1]
    with _bench(ssh):
        assert ssh.run("cat > %s/c64.bin" % BENCH, stdin=data)[0] == 0
        assert ssh.run("cat > %s/c64.txt" % BENCH, stdin=text)[0] == 0
        t0 = time.monotonic()
        rc, got, err = ssh.run("cat %s/c64.bin" % BENCH)
        secs = time.monotonic() - t0
        assert rc == 0 and got == data, "cat over an exec: %d of %d bytes, %r" % (
            len(got), len(data), err)
        t, free0 = _session(ssh, zero)
        try:
            at = t.mark()
            t.send(b"cat %s/c64.txt\r" % BENCH.encode())
            assert t.expect(re.escape(last) + rb"\r\n[^\r\n]*\$ $", at, 120), \
                "the terminal did not get to the last line: %r" % t.since(at)[-300:]
            free1 = _free_live(t)
            _still_up(zero, t)
        finally:
            t.close()
    print("%s: 64 KB by cat over an exec in %.1f s; internal RAM free %s -> %s"
          % (zero.name, secs, free0, free1))
    _heap(zero, "after cat of 64 KB")


SSH_TAKEN = b"another session signed in; this one is closing"


@needs("headless")
def test_a_second_ssh_session_ends_the_first(zero, ssh, tmp_path):
    """Owner, 2026-11-25: one session at a time, the newest. A wrong
    password and a connection that never signs in (held past the server's
    30 s sign-in timeout) end nobody; a second session that signs in runs,
    and the first reads why it closes and is ended."""
    import socket
    a, _f = _session(ssh, zero)
    b = None
    try:
        assert b"one" in (a.command("echo one") or b"")
        wrong = Z.Ssh(_host(zero), "not-" + zero.password, str(tmp_path / "wrong"))
        rc, _o, _e = wrong.run("echo in", timeout=60)
        assert rc != 0, "a wrong password signed in"
        with socket.create_connection((_host(zero), 22), timeout=10) as idle:
            # held until the server's sign-in timeout ends it (its banner,
            # then the end of the stream), within 35 s
            idle.settimeout(1.0)
            end = time.monotonic() + 35
            while time.monotonic() < end:
                try:
                    if not idle.recv(256):
                        break
                except socket.timeout:
                    pass
                except OSError:
                    break
        said = a.command("echo still-one")
        assert a.alive() and said is not None and b"still-one" in said, \
            "a session that did not sign in ended the one signed in: %r" % a.since(0)[-300:]
        b, _f = _session(ssh, zero)
        said = b.command("echo two")
        assert said is not None and b"two" in said, "the second session: %r" % b.since(0)[-300:]
        end = time.monotonic() + 20
        while a.alive() and time.monotonic() < end:
            time.sleep(0.2)
        print("%s: the first session %s once the second signed in: %r"
              % (zero.name, "ended" if not a.alive() else "ran on", a.since(0)[-200:]))
        assert not a.alive(), "the first session ran on beside the second"
        assert SSH_TAKEN in a.since(0), "the first session was not told why: %r" % \
            a.since(0)[-300:]
        _still_up(zero, b)
    finally:
        a.close()
        if b is not None:
            b.close()


# -- files and saves through the page ---------------------------------------------------------


PLAIN_MAIN = "def _init():\n    pass\n\ndef _update(dt):\n    pass\n\ndef _draw():\n    cls(1)\n"

# A game that keeps a count of its runs in pmem(0) and cells 1-8 from it: in
# Lua, which runs without the trust a Python cart asks the person for.
SAVES_LUA = """n = 0

function _init()
  n = pmem(0) + 1
  pmem(0, n)
  for i = 1, 8 do pmem(i, n * 1000 + i) end
end

function _update(dt)
end

function _draw()
  cls(n % 16)
end
"""


def _png(w, h):
    """A PNG of random pixels: bytes that do not compress, as a photo's."""
    import struct
    import zlib

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + \
            struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"".join(b"\0" + os.urandom(w * 3) for _ in range(h))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + \
        chunk(b"IDAT", zlib.compress(raw, 1)) + chunk(b"IEND", b"")


def _bench_cart(tmp, stem, title, main=PLAIN_MAIN, files=None, lua=False, service=None):
    """A cart `zbench.<stem>.moy` (a Python one, or `lua`; an app with its
    own Lua service of source `service`), packed as the archive the page
    imports under that name: (the archive's path, the folder it lands in,
    {file: bytes})."""
    from runtime.carts import moy_pack
    folder = "zbench.%s.moy" % stem
    src = tmp / "src" / folder
    src.mkdir(parents=True)
    ven = {"type": "game", "permissions": ["graphics", "input"]}
    if service is not None:
        ven = {"type": "app", "permissions": [], "entries": {"service": "service.lua"}}
    content = {"manifest.json": json.dumps({
        "format": "moy-1", "version": 1, "title": title, "id": folder[:-4],
        "runtime": "lua" if lua else "python", "main": "main.lua" if lua else "main.py",
        "canvas": "128x128", "input": ["keyboard", "touch"],
        "moybyte": ven}, indent=1).encode(), "main.lua" if lua else "main.py": main.encode()}
    if service is not None:
        content["service.lua"] = service.encode()
    content.update(files or {})
    for name, data in content.items():
        (src / name).write_bytes(data)
    drop = tmp / "drop"
    drop.mkdir(exist_ok=True)
    archive = drop / folder
    moy_pack.pack(str(src), str(archive))
    return archive, folder, content


# The page's sync after a change: a batch the board took since `__ack0`
# was read, and none on its way.
ACK0 = {"js": "window.__moyState().then(function (s) { window.__ack0 = s.sync.acked; return 1; })"}
# ... and none for SYNC_STILL_MS after it: the page sweeps its store once a
# second, and an app's own writes wait at most 2.5 s (the settings' throttle).
SYNC_STILL_MS = 3000
SYNCED = [{"waitFor": "(async () => { const a = await window.__moyState(); "
                      "if (!a.sync || a.sync.acked <= window.__ack0 || a.sync.busy) return false; "
                      "await new Promise(r => setTimeout(r, %d)); "
                      "const s = await window.__moyState(); "
                      "return !s.sync.busy && s.sync.acked === a.sync.acked; })()" % SYNC_STILL_MS,
           "timeout": 180000}]
# The console as its person finds it once it stands: it has drawn, and what
# its start wrote is on its way or gone.
STANDS = {"waitFor": "window.__moyState().then(function (s) { return s.frames > 2 && "
                     "s.stack.length > 0 && !s.sync.busy; })", "timeout": 60000}
LIVE_NOW = {"waitFor": "document.getElementById('s').textContent == 'live'", "timeout": 120000}


def _import_steps(tag, synced=True):
    """The archive MOY_UPLOAD names imported through the page's import (the
    file a person picks or drops), then synced to the board."""
    return [
        {"file": "$MOY_UPLOAD", "as": "__up"},
        ACK0,
        {"js": "pzImport(new File([window.__up], window.__upName)), 1"},
        {"waitFor": "!!window.__moyImported", "timeout": 60000},
        {"js": "'%s ' + JSON.stringify(window.__moyImported)" % tag},
    ] + (SYNCED if synced else [])


def _open_steps(folder, title):
    return [ACK0, {"js": "WORKER.postMessage({t: 'open', cart: %s}), 1" % json.dumps(folder)},
            {"waitFor": "window.__moyState().then(function (s) { return s.cart == %s; })"
                        % json.dumps(title), "timeout": 60000}] + SYNCED


SHELF = {"js": "(pzAsk(), new Promise(function (ok) { setTimeout(function () { ok('SHELF ' + "
               "JSON.stringify(window.__moyCarts || [])); "
               "}, 1500); }))"}
STATE = ("window.__moyState().then(function (s) { return '%s ' + JSON.stringify({cart: s.cart, "
         "stack: s.stack, screen: s.screen, error: s.cart_error, notice: s.notice, "
         "system: s.system, sync: s.sync, live: s.live && {opens: s.live.opens, "
         "drops: s.live.drops}}); })")
# What the page shows a person: every visible element's own text.
PAGE_SAYS = ("'%s ' + JSON.stringify({imported: window.__moyImported || null, "
             "s: document.getElementById('s').textContent, said: Array.prototype.slice.call("
             "document.querySelectorAll('body *')).filter(function (e) { return "
             "e.offsetParent !== null && !e.children.length && e.textContent.trim(); })"
             ".map(function (e) { return e.textContent.trim(); }).slice(0, 60)})")


def _remove(ssh, folder):
    """A bench cart taken off the board as its shell does (`rm -r` of its
    folder): (status, stdout, stderr)."""
    return ssh.run("rm -r %s/%s" % (CARTS, folder))


def _cat(ssh, path):
    rc, data, err = ssh.run("cat %s" % path)
    return data if rc == 0 else None


def _differs(ssh, folder, content):
    """The files of `content` the board's `folder` does not hold byte for byte."""
    return [n for n, data in content.items()
            if _cat(ssh, "%s/%s/%s" % (CARTS, folder, n)) != data]


EXPORT = ("(function () { window.__exp = null; pzDownload = function (name, buf) { "
          "var b = new Uint8Array(buf), s = ''; for (var i = 0; i < b.length; i += 0x8000) "
          "s += String.fromCharCode.apply(null, b.subarray(i, i + 0x8000)); "
          "window.__exp = JSON.stringify({name: name, b64: btoa(s)}); }; "
          "WORKER.postMessage({t: 'export', cart: %s}); return 1; })()")


def _exported(out, folder):
    """The files of the archive the page exported: {name: bytes}."""
    import base64
    import io
    import zipfile
    got = _tagged(out, "EXPORTED")
    assert got, "the page exported nothing:\n" + out[-1500:]
    z = zipfile.ZipFile(io.BytesIO(base64.b64decode(got["b64"])))
    return {n.split("/", 1)[1]: z.read(n) for n in z.namelist()
            if n.startswith(folder + "/") and not n.endswith("/")}


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_cart_uploaded_from_the_page_reads_back_byte_exact(zero, mirror, ssh, tmp_path):
    """A `.moy` archive picked in the page's import (a cover of random
    pixels and 16 KB of text beside its code) lands on the board byte for
    byte; a browser that never saw it exports it back from the board's copy
    byte for byte; removed, the next page's shelf lacks it."""
    archive, folder, content = _bench_cart(
        tmp_path, "files", "Zero Bench Files",
        files={"cover.png": _png(64, 48), "notes.txt": _text_file(16 * 1024)})
    try:
        out = _browse(zero, zero.url, sign_in(zero) + _import_steps("IMPORTED"),
                      tmp_path / "up", env={"MOY_UPLOAD": str(archive)})
        said = _tagged(out, "IMPORTED")
        assert said and folder in said, "the page's import: %s" % said
        assert not _differs(ssh, folder, content), \
            "the board's copy differs: %s" % _differs(ssh, folder, content)
        steps = sign_in(zero) + [STANDS, {"js": EXPORT % json.dumps(folder)},
                                 {"waitFor": "!!window.__exp", "timeout": 60000},
                                 {"js": "'EXPORTED ' + window.__exp"}]
        with _fresh_browser(zero, tmp_path / "back") as other:
            back = _exported(other.run(steps, query="?handheld=1&dev=1"), folder)
        apart = [n for n in content if back.get(n) != content[n]]
        assert not apart, "the page's read-back differs in %s (it holds %s)" % (
            apart, sorted(back))
        # the store's backups of what it saved are its own: no listing shows one
        rc, ls, _e = ssh.run("ls -a %s/%s; find %s/%s" % (CARTS, folder, CARTS, folder))
        assert rc == 0 and b"moybak" not in ls, ls
        rc, _o, err = _remove(ssh, folder)
        assert rc == 0, "rm -r of the cart's folder: %r; the folder: %r" % (
            _o + err, ssh.run("ls -l %s/%s" % (CARTS, folder)))
        with _fresh_browser(zero, tmp_path / "gone") as other:
            shelf = _tagged(other.run(sign_in(zero) + [STANDS, SHELF],
                                      query="?handheld=1&dev=1"), "SHELF")
        assert shelf is not None and folder not in shelf, shelf
    finally:
        _remove(ssh, folder)


BACKUP_CART = "zbench.backup.moy"
MANY = "zbench.many%d.moy"
MANIES = 8
BACKUP_PAGE = ("window.__moyState().then(function (s) { var p = s.backup; return !!p && (%s); })")
BACKUP_SAYS = {"js": "window.__moyState().then(function (s) { return 'BACKUP ' + JSON.stringify(s.backup); })"}


def _backup_open(z):
    """Settings' Backups page, as a person comes to it."""
    return sign_in(z) + [web_e2e.DRAWN, {"wait": 2500}] + web_e2e.menu_pick("Settings") + \
        web_e2e.settings_row("backups") + [{"waitFor": BACKUP_PAGE % "p.view == 'list'", "timeout": 20000},
                                           {"wait": 500}, {"page": "list"}]


def _backup_page(z, out, query):
    """Back up to this computer, on the page `query` loads: what the browser
    was handed ({n, crc, ms})."""
    steps = _backup_open(z) + [
        {"js": "(() => { const o = URL.createObjectURL; URL.createObjectURL = b => { window.__blob = b; "
               "return o.call(URL, b); }; return 1; })()"},
        {"key": "Enter"}, {"waitFor": BACKUP_PAGE % "p.view == 'ask'", "timeout": 60000}, {"page": "ask"},
        {"js": "window.__t0 = performance.now(), 1"}, {"key": "Enter"},
        {"waitFor": BACKUP_PAGE % "p.view == 'end'", "timeout": 300000},
        {"js": "window.__ms = performance.now() - window.__t0, 1"}, {"page": "end"}, BACKUP_SAYS,
        # its CRC-32: a page over plain http has no crypto.subtle
        {"js": "window.__blob.arrayBuffer().then(b => { let c = -1; for (const x of new Uint8Array(b)) { "
               "c ^= x; for (let k = 0; k < 8; k++) c = c & 1 ? (c >>> 1) ^ 0xEDB88320 : c >>> 1; } "
               "return 'SAVED ' + JSON.stringify({n: b.byteLength, ms: window.__ms, crc: ~c >>> 0}); })"}]
    got = _browse(z, z.url, steps, out, query=query)
    saved = _tagged(got, "SAVED")
    assert saved, "the page saved nothing: %s" % _tagged(got, "BACKUP")
    return saved


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_page_keeps_the_board_s_backup_and_no_secret_travels(zero, mirror, ssh, tmp_path):
    """Back up to this computer, on a phone's page and then a laptop's, and
    once more by this process, which opens it (#480): one archive, byte for
    byte, whole, with the bench cart's files as the board holds them and none
    of the store's secrets. Nothing is put back on a board with no screen. A
    store of more files than the C3's heap can name is said to be so at once,
    and the board serves on."""
    import io
    import zipfile
    from runtime.carts import moy_backup
    _needs_password(zero)
    big = os.urandom(60000)
    try:
        rc, _o, err = ssh.run("mkdir %s/%s" % (CARTS, BACKUP_CART))
        assert rc == 0, err
        for name, data in (("main.lua", b"function draw() cls(1) end\n"), ("big.bin", big)):
            rc, _o, err = ssh.run("cat > %s/%s/%s" % (CARTS, BACKUP_CART, name), stdin=data)
            assert rc == 0, err
        phone = _backup_page(zero, tmp_path / "phone", "?handheld=1&dev=1")
        laptop = _backup_page(zero, tmp_path / "laptop", "?dev=1&desktop=1&size=1024x600")
        zero.browser().leave()

        sock = BoardPage(zero.url, "zbench")
        page = sock.signed(lambda b: b.pair_password(zero.password))
        d = page.json("POST", "/backup", {"action": "look"})[1]
        while d["state"] == "looking":
            time.sleep(0.05)
            d = page.json("GET", "/backup?job=%d" % d["job"])[1]
        assert d["state"] == "ready" and d["restore"] is False, d
        job = d["job"]
        t0 = time.monotonic()
        d = page.json("POST", "/backup", {"action": "write", "job": job, "files": True})[1]
        got = b""
        while not (d["state"] == "done" and d["size"] == len(got)):
            assert d["state"] in ("copying", "done"), d
            st, b = page.call("GET", "/backup?job=%d&at=%d" % (job, len(got)))
            assert st == 200, (st, b[:200])
            got += b
            if not b:
                d = page.json("GET", "/backup?job=%d" % job)[1]
        secs = time.monotonic() - t0
        page.json("POST", "/backup", {"action": "stop", "job": job})
        print("%s: a backup of %d bytes: phone %.1f s, laptop %.1f s, this process %.1f s (%.0f KB/s)"
              % (zero.name, len(got), phone["ms"] / 1000, laptop["ms"] / 1000, secs, len(got) / 1024 / secs))
        assert phone["crc"] == laptop["crc"] == zlib.crc32(got), \
            (phone["n"], laptop["n"], len(got))
        with zipfile.ZipFile(io.BytesIO(got)) as z:
            assert z.testzip() is None
            names = z.namelist()
            held = {n.split("/", 1)[1] for n in names}
            assert z.read(moy_backup.TOP + "/carts/%s/big.bin" % BACKUP_CART) == big
            assert "carts/%s/main.lua" % BACKUP_CART in held
            strange = [n for n in names if moy_backup.held_name(n.encode()) is None]
            assert not strange and not any(n.startswith("system") or "wifi" in n for n in held), \
                (strange, len(held))
            secrets = [zero.password] + [p for path, doc in zero.before_files.items()
                                         if path.endswith("wifi.json") for p in networks(doc).values()]
            told = sum(1 for n in names for s in secrets if s and s.encode() in z.read(n))
        assert told == 0, "%d of the archive's files hold a password" % told

        st, d = page.json("POST", "/backup", {"action": "restore", "name": "x.zip", "size": len(got)})
        assert st == 409 and d["restore"] is False, (st, d)
        sock.drop()

        for k in range(MANIES):
            rc, _o, err = ssh.run("mkdir {0} && cd {0} && for a in 0 1 2 3; do for b in 0 1 2 3 4 5 6 7 8 9; "
                                  "do echo $a$b > part$a$b.lua; done; done".format(CARTS + "/" + MANY % k))
            assert rc == 0, err
        out = _browse(zero, zero.url, _backup_open(zero) + [
            {"key": "Enter"}, {"waitFor": BACKUP_PAGE % "p.view == 'ask' || p.said", "timeout": 60000},
            {"page": "many"}, BACKUP_SAYS, {"key": "Escape"}, {"wait": 2000}], tmp_path / "many")
        said = _tagged(out, "BACKUP")
        print("%s: 320 files more: %s" % (zero.name, said))
        if zero.name == "c3_zero":
            assert "too many files" in said["said"], said
        else:
            assert said["view"] == "ask", said
        assert _get(zero.url + "/")
    finally:
        for name in [BACKUP_CART] + [MANY % k for k in range(MANIES)]:
            _remove(ssh, name)


FILES = STORE + "/files"
FILES_DESK = "?dev=1&desktop=1&size=1024x600"
OPEN_FILES = [STANDS,
              {"js": "WORKER.postMessage({t: 'open', cart: 'moybyte.files.moy'}), 1"},
              {"waitFor": "window.__moyState().then(s => s.stack.includes('files') && !!s.input.stop)",
               "timeout": 20000}, ACK0]
FILES_SENT = SYNCED + [{"shot": "after"}]


def _walk(page, key, stop, most=120):
    """`key` pressed until the page's focus rests on `stop`: where a button
    lies differs with the board's desk and radios, its name does not."""
    code = {"Tab": 9, "ArrowRight": 273}[key]
    seen = _tagged(page.run([{"js": "(async () => { %s; const seen = []; "
                                    "for (let n = 0; n < %d; n++) { "
                                    "seen.push((await window.__moyState()).input.stop); "
                                    "if (seen[seen.length - 1] === %s) break; "
                                    "await press(%d); } "
                                    "return 'WALK ' + JSON.stringify(seen); })()"
                                    % (web_e2e.PRESS_JS, most, json.dumps(stop), code)}],
                            quiet=True), "WALK")
    if seen[-1] != stop:
        pytest.fail("the focus never rested on %s; it passed %s" % (stop, seen))


def _in_files(page, place, verb):
    """In the open Files: `place`'s first row, then `verb` (Delete's key, or
    the foot's button of that name)."""
    _walk(page, "Tab", place + "/open_place")
    page.run([{"key": "Enter"}], quiet=True)
    # On the place's first row by itself, or on nothing: a walk from an empty
    # place comes to another's rows, which are a person's.
    out = page.run([{"waitFor": "%s.then(function (s) { return s == 'STOP \"r0/open\"'; })" % STOP,
                     "timeout": 20000}, {"shot": "opened"}, {"js": STOP}], quiet=True)
    assert _tagged(out, "STOP") == "r0/open", "no row of %s after 20 s: the focus is on %s" % (
        place, _tagged(out, "STOP"))
    if verb == "Delete":
        page.run([{"shot": "before"}, {"key": verb}])
        return
    _walk(page, "ArrowRight", verb)
    page.run([{"shot": "before"}, {"key": "Enter"}])
    if verb == "empty":                     # asked first, on Cancel
        page.run([{"wait": 1500}, {"shot": "asked"}, {"key": "ArrowRight"}, {"wait": 300},
                  {"key": "Enter"}])


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_delete_in_the_page_s_files_is_in_the_board_s_trash(zero, mirror, ssh, tmp_path):
    """Files on the page deletes a file: the board has it in its own Trash,
    byte for byte. A page loaded after that restores it by name alone; the
    board's shell takes it out of the Trash and the next page has it back;
    emptied on the page, the board's Trash is empty, its folders gone: the
    files the store held before, and no folder more."""
    body = _text_file(5000, "trash")
    here, there = FILES + "/Downloads/zbench.txt", FILES + "/.Trash/downloads/zbench.txt"

    def files():
        return {ln for ln in ssh.run("find %s" % FILES)[1].decode().splitlines()
                if ln.startswith(FILES) and not ln.endswith("/.sh_history")}

    before = files()
    held = [ln for ln in before if ln.startswith(FILES + "/.Trash/")
            and "." in ln.rsplit("/", 1)[1].lstrip(".")]
    assert ssh.run("mkdir -p %s/Downloads; cat > %s" % (FILES, here), stdin=body)[0] == 0
    assert _cat(ssh, here) == body

    def page(name, place, verb):
        _browse(zero, zero.url, sign_in(zero) + OPEN_FILES, tmp_path / name, query=FILES_DESK)
        _in_files(zero.browser(), place, verb)
        zero.browser().run(FILES_SENT)
        zero.browser().leave()

    try:
        page("delete", "downloads", "Delete")
        assert _cat(ssh, here) is None and _cat(ssh, there) == body, "deleted on the page"
        page("restore", "trash", "v_restore")
        assert _cat(ssh, there) is None and _cat(ssh, here) == body, "restored on the page"
        page("again", "downloads", "Delete")
        assert _cat(ssh, here) is None and _cat(ssh, there) == body, "deleted again"
        rc, out, err = ssh.run("mv %s %s" % (there, here))
        assert rc == 0, out + err
        page("last", "downloads", "Delete")
        assert _cat(ssh, here) is None and _cat(ssh, there) == body, "the board's own restore, deleted"
        if held:
            print("%s: its Trash held %d before: not emptied" % (zero.name, len(held)))
        else:
            page("empty", "trash", "empty")
            assert _cat(ssh, here) is None and _cat(ssh, there) is None, "emptied on the page"
            more = {f for f in files() - before if f not in (FILES, FILES + "/Downloads")}
            assert not more, "an emptied Trash leaves %s" % sorted(more)
    finally:
        ssh.run("rm -f %s %s" % (here, there))
        for d in (FILES + "/Downloads", FILES):     # made here, and empty again
            if d not in before:
                ssh.run("rmdir %s" % d)


def _pmem(ssh, folder, tmp):
    """The cart's pmem cells as the board keeps them, None with no record."""
    data = _cat(ssh, "%s/%s/pmem.bin" % (CARTS, folder))
    if data is None:
        return None
    d = tmp / ("pmem%d" % len(list(tmp.glob("pmem*"))))
    d.mkdir(parents=True)
    (d / "pmem.bin").write_bytes(data)
    from runtime.carts import moy_carts
    from runtime.toolkit import widgets
    pm = widgets.Pmem()
    moy_carts.load_pmem(str(d), pm.cells)
    return [pm.cell(i) for i in range(pm.CELLS)]


def _pmem_kept(ssh, folder, tmp, runs, timeout=30.0):
    """The cells once the board has those of the game's run number `runs`,
    whose page stays: a game's cells are saved ten seconds into its run
    (MOYCORE_PMEM_SAVE_MS), then synced; or what it has at `timeout`."""
    end = time.monotonic() + timeout
    while True:
        cells = _pmem(ssh, folder, tmp)
        if cells and cells[0] == runs or time.monotonic() > end:
            return cells
        time.sleep(1.0)


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_game_s_pmem_saves_are_back_after_a_reboot(zero, mirror, ssh, tmp_path):
    """A game run on the page writes its pmem cells; the board keeps them
    across a reboot, and the game run again on a new page reads them back
    (its count of runs goes on from them)."""
    title = "Zero Bench Saves"
    archive, folder, _c = _bench_cart(tmp_path, "saves", title, main=SAVES_LUA, lua=True)
    try:
        steps = sign_in(zero) + _import_steps("IMPORTED") + _open_steps(folder, title) + \
            [{"js": STATE % "RAN"}]
        out = _browse(zero, zero.url, steps, tmp_path / "run1", env={"MOY_UPLOAD": str(archive)})
        ran = _tagged(out, "RAN")
        assert ran and ran["cart"] == title and not ran["error"], ran
        first = _pmem_kept(ssh, folder, tmp_path, 1)
        zero.restart()
        kept = _pmem(ssh, folder, tmp_path)
        print("%s: pmem after the run %s, after the reboot %s"
              % (zero.name, first and first[:9], kept and kept[:9]))
        assert kept is not None and kept[:9] == [1] + [1000 + i for i in range(1, 9)], kept
        with _fresh_browser(zero, tmp_path / "run2") as other:
            other.run(sign_in(zero) + [STANDS] + _open_steps(folder, title),
                      query="?handheld=1&dev=1")
            again = _pmem_kept(ssh, folder, tmp_path, 2)
        print("%s: pmem after the second run %s" % (zero.name, again and again[:9]))
        assert again is not None and again[:9] == [2] + [2000 + i for i in range(1, 9)], \
            "the game did not read its cells back: %s" % (again and again[:9])
    finally:
        _remove(ssh, folder)


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_film_cart_plays_in_the_page_from_the_board_s_store(zero, mirror, tmp_path):
    """Moybyte Island written into the board's store as an install lands it
    (its seven files, its atlases one image pack): the page's pull brings
    its film.bin and images.moypak as their bytes (moy_sync.BINARY_SUFFIXES)
    and the page plays the film, dozens of colours a frame where a page
    without its film draws two lines of text. Three frames a second and a
    half apart: one falls on a cut now and then (two colours at 26.4 s),
    never all three."""
    folder = "moybyte.moybyte_island.moy"
    src = ROOT / "system_carts" / folder
    dst = CARTS + "/" + folder
    taken = []
    try:
        with zero.repl() as r:
            taken = _room_for(zero, r, src)
            r.mkdirs(dst)
            for p in sorted(src.iterdir()):
                r.write(dst + "/" + p.name, p.read_bytes())
        steps = sign_in(zero) + [STANDS] + _open_steps(folder, "Moybyte Island") + \
            [{"wait": 6000}, {"js": STATE % "FILM"}, {"shot": "film0"}, {"wait": 1500},
             {"shot": "film1"}, {"wait": 1500}, {"shot": "film2"}]
        out = _browse(zero, zero.url, steps, tmp_path / "film")
        ran = _tagged(out, "FILM")
        assert ran and ran["cart"] == "Moybyte Island" and not ran["error"], ran
        from PIL import Image
        colours = []
        for i in range(3):
            with Image.open(tmp_path / "film" / ("film%d.png" % i)) as im:
                colours.append(len(im.convert("RGB").getcolors(1 << 24)))
        print("%s: the film's frames in the page have %s colours" % (zero.name, colours))
        assert max(colours) > 12, (colours, ran.get("sync"))
    finally:
        with zero.repl() as r:
            r.remove(dst)
            _room_back(r, taken)


def _room_for(zero, r, src):
    """Room in the store for host folder `src` and FILL_SLACK blocks beside
    it, made where the store as found has none: the carts the flash
    installed (`[roster] install`), the largest first, taken off with their
    install records, as a person makes room for a cart. The C3's store holds
    Moybyte Island only so. -> what was taken, for `_room_back`."""
    bs, free = r.eval("(lambda s: (s[0], s[3]))(__import__('os').statvfs(%r))" % STORE)
    need = 1 + FILL_SLACK + sum(-(-p.stat().st_size // bs) for p in src.iterdir())
    if free >= need:
        return []
    tree = r.tree(CARTS)
    installs = board_config.load(zero.dir).get("roster", {}).get("install", ())
    held = sorted(((sum(n for p, n in tree.items() if p.startswith(d + "/") and n > 0), d)
                   for d in (CARTS + "/" + c + ".moy" for c in installs) if d in tree),
                  reverse=True)
    got = r.read(RECORD)
    rec = json.loads(got) if got else {}
    taken = []
    for _size, d in held:
        if free >= need:
            break
        name = d.rsplit("/", 1)[1]
        taken.append((d, {p: r.read(p) for p, n in r.tree(d).items() if n >= 0},
                      (rec.get("carts") or {}).pop(name, None)))
        r.remove(d)
        free = r.eval("__import__('os').statvfs(%r)[3]" % STORE)
    if any(t[2] is not None for t in taken):
        r.write(RECORD, json.dumps(rec).encode())
    print("%s: %s needs %d blocks of the store's %d free; taken off for it: %s"
          % (zero.name, src.name, need, free, [t[0].rsplit("/", 1)[1] for t in taken]))
    if free < need:
        new = sorted((p, n) for p, n in r.tree(STORE).items() if p not in zero.before_tree)
        _room_back(r, taken)
        pytest.fail("the store holds no room for %s with every installed cart off: %d blocks "
                    "free, %d needed; the suite added %s" % (src.name, free, need, new))
    return taken


def _room_back(r, taken):
    """The carts `_room_for` took off, written back with their records."""
    if not taken:
        return
    for d, files, _entry in taken:
        r.mkdirs(d)
        for p, data in sorted(files.items()):
            r.mkdirs(p.rsplit("/", 1)[0])
            r.write(p, data)
    got = r.read(RECORD)
    rec = json.loads(got) if got else {}
    for d, _files, entry in taken:
        if entry is not None:
            rec.setdefault("carts", {})[d.rsplit("/", 1)[1]] = entry
    r.write(RECORD, json.dumps(rec).encode())


FILL = STORE + "/zbench_fill.bin"
FILL_SLACK = 4               # blocks left free: a pairing's keys and a batch's staging
# What the page says of a store with no room. Never a bare "full": the bench
# cart's own folder has the word, and the page names that folder when it
# imports it.
FULL_WORDS = re.compile(r"storage is full|no room|no space|out of space|not enough", re.I)
FULL_JS = "/storage is full|no room|no space|out of space|not enough/i"


def _presses(*codes):
    """A step that presses each key code in turn, each taken by the console
    before the next (web_e2e.PRESS_JS)."""
    return {"js": "(function () { %s; return %s.reduce(function (p, k) { return p.then("
                  "function () { return press(k); }); }, Promise.resolve()).then(function () "
                  "{ return 1; }); })()" % (web_e2e.PRESS_JS, json.dumps(list(codes)))}


DOWN, LEFT, RIGHT = 275, 272, 273
# A change the store has taken: a batch acked since ACK0, none on its way,
# and none for longer than the custom theme's write throttle (2.5 s).
APPEARANCE_SYNCED = [{"waitFor": "(async () => { const a = await window.__moyState(); "
                                 "await new Promise(r => setTimeout(r, 4000)); "
                                 "const s = await window.__moyState(); return "
                                 "a.sync.acked > window.__ack0 && !s.sync.busy && "
                                 "s.sync.acked === a.sync.acked; })()", "timeout": 120000}]
THEME = "window.__moyState().then(function (s) { return '%s ' + JSON.stringify(s.theme); })"


def _appearance_change(tag, row, code):
    return web_e2e.page_stop(row) + [ACK0, _presses(code)] + APPEARANCE_SYNCED + [{"js": THEME % tag}]


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_appearance_changes_reach_the_board_and_it_keeps_serving(zero, mirror, ssh, tmp_path):
    """Theme and wallpaper on the board's page, the changes a person makes in a row
    (issue 269's crash): Tint makes the custom theme, then Window style,
    Font and Code font change it, then Keep as a theme renames it. Every
    change reaches the store, no write is refused, the page never says the
    board went away, the board answers after, and the kept theme is a whole
    cart on the board."""
    _needs_password(zero)
    had = _setting(ssh, "theme")
    _rc, ls0, _err = ssh.run("ls %s" % CARTS)
    log = []
    steps = sign_in(zero) + web_e2e.menu_pick("Settings") + web_e2e.settings_row("appearance") + [
        {"waitFor": "window.__moyState().then(s => (s.input.stop || '').endsWith('/use'))",
         "timeout": 30000}, {"wait": 1000},
        ] + _appearance_change("TINT", "tint", RIGHT) + _appearance_change("FRAME", "frame", RIGHT) + \
        _appearance_change("FONT", "font", RIGHT) + _appearance_change("CODE", "code", LEFT) + \
        web_e2e.page_stop("name_ask") + [
        {"key": "Enter"}, {"wait": 1000},
        {"js": "(function(){'zbench'.split('').forEach(function(c){"
               "send({type:'key',code:c.charCodeAt(0)});});return 1;})()"},
        {"wait": 1000}, ACK0,
        {"js": "send({type:'key',code:13}), 1"}] + APPEARANCE_SYNCED + [
        {"js": THEME % "KEPT"},
        {"js": "'PAGE ' + JSON.stringify({s: document.getElementById('s').textContent, "
               "link: window.__moyLink || ''})"},
    ]
    made = []
    try:
        out = _browse(zero, zero.url, steps, tmp_path / "appearance", query="?dev=1&desktop=1",
                      timeout=900,
                      on_line=lambda _l: log.extend(_board_lines(zero)))
        log.extend(_board_lines(zero, 2.0))
        _rc, ls1, _err = ssh.run("ls %s" % CARTS)
        made = sorted(set(ls1.decode().replace("/", "").split())
                      - set(ls0.decode().replace("/", "").split()))
        themes = [_tagged(out, t) for t in ("TINT", "FRAME", "FONT", "CODE", "KEPT")]
        page = _tagged(out, "PAGE")
        trouble = [ln for ln in log if BOARD_TROUBLE.search(ln)]
        print("%s: themes %s; page %s; new on the board %s; the board's lines: %s"
              % (zero.name, themes, page, made, log[-20:]))
        assert themes[0]["name"] == "custom", themes
        assert themes[-1]["name"] != "custom", "Keep as a theme kept nothing: %s" % themes
        assert page == {"s": "live", "link": ""}, "the page says the board went: %s" % page
        assert not trouble, "the board's log: %s" % trouble
        _get(zero.url + "/sync", timeout=10)
        assert len(made) == 1 and made[0].endswith(".moy"), "the store's new folders: %s" % made
        rc, files, _err = ssh.run("ls %s/%s" % (CARTS, made[0]))
        assert rc == 0 and b"manifest.json" in files.split(), files
    finally:
        for f in made:
            _remove(ssh, f)
        ssh.run("settings unset theme" if had is None
                else "settings set theme %s" % json.dumps(had))


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_full_store_refuses_a_cart_says_so_and_corrupts_nothing(zero, mirror, tmp_path):
    """The store filled by a bench file to a few blocks, a cart imported on
    the page does not fit: the page tells the person (not a silent loss),
    no file of the store changes, none is left half-written, and the
    bench file and what landed go after."""
    _needs_password(zero)
    archive, folder, content = _bench_cart(tmp_path, "full", "Zero Bench Full",
                                           files={"cover.png": _png(128, 96)})
    with zero.repl() as r:
        tree0, files0 = _snapshot(r)
        bs, free = r.eval("(lambda s: (s[0], s[3]))(__import__('os').statvfs(%r))" % STORE)
        fill = max(0, free - FILL_SLACK) * bs
        r.run("f=open(%r,'wb')\nb=bytes(4096)\nn=%d\nwhile n>0:\n k=min(n,4096)\n"
              " f.write(b[:k])\n n-=k\nf.close()" % (FILL, fill), timeout=600)
        left = r.eval("__import__('os').statvfs(%r)[3]" % STORE)
    print("%s: the store filled with %d KB, %d blocks of %d B left"
          % (zero.name, fill // 1024, left, bs))
    log = []
    try:
        steps = sign_in(zero) + _import_steps("IMPORTED", synced=False) + \
            [{"waitFor": "(function () { var t = (%s); return %s.test(t); })()" % (
                PAGE_SAYS % "", FULL_JS), "timeout": 30000},
             {"wait": 5000}, {"js": PAGE_SAYS % "SAID"}, {"js": STATE % "STATE"},
             {"shot": "full"}]
        out = _browse(zero, zero.url, steps, tmp_path / "full", check=False,
                      env={"MOY_UPLOAD": str(archive)},
                      on_line=lambda _l: log.extend(_board_lines(zero)))
    finally:
        with zero.repl() as r:
            left_after = r.eval("__import__('os').statvfs(%r)[3]" % STORE)
            filled = r.eval("__import__('os').stat(%r)[6]" % FILL)
            r.remove(FILL)
            try:
                landed = r.tree(CARTS + "/" + folder)
            except Z.ReplError:
                landed = {}
            r.remove(CARTS + "/" + folder)
            tree1, files1 = _snapshot(r)
    said, state = _tagged(out, "SAID"), _tagged(out, "STATE")
    refused = [ln for ln in log if "refused" in ln or "Errno" in ln]
    print("%s: the page said %s; its state %s; the board: %s; landed: %s; after it "
          "the fill held %d B and %d blocks were free"
          % (zero.name, said, state, refused[-5:], landed, filled, left_after))
    # what a page's pairing writes, the publish marker every save overwrites
    # (runtime/carts/moy_fs.py: never cleared), the settings the page keeps
    # on the board (a Zero keeps everything its page sets:
    # runtime/carts/moy_sync.py's key_class) and the apps' prefs, which a
    # running service writes as it works (Moy Mesh a node it heard), each
    # with its backup: a full store leaves each whole, a `key = value` row a
    # line
    settings = STORE + "/system/settings"
    ours = (STORE + "/system/webkeys", STORE + "/.publish", settings,
            STORE + "/system/.settings.moybak")
    rows = (files1.get(settings) or b"").decode()
    assert rows.endswith("\n") and all(_settings_row(ln) for ln in rows.splitlines()), \
        "the settings were left torn: %r" % rows[-300:]
    prefs = sorted(p for p in set(tree0) | set(tree1) if PREFS_FILE.match(p))
    for p in prefs:
        text = (files1.get(p) or b"").decode()
        assert not text or _whole_rows(text, p.endswith(".moybak")), \
            "%s was left torn: %r" % (p, text[-300:])
    ours += tuple(prefs)
    changed = sorted(p for p, data in files0.items() if p not in ours and files1.get(p) != data)
    sizes = sorted(p for p, s in tree0.items() if p not in ours and tree1.get(p) != s)
    new = sorted(p for p in tree1 if p not in tree0 and p not in ours)
    half = sorted(p for p, s in landed.items()
                  if s >= 0 and p.rsplit("/", 1)[-1] in content
                  and s != len(content[p.rsplit("/", 1)[-1]]))
    assert not changed and not sizes, "files of the store changed: %s %s" % (changed, sizes)
    assert not new, "left behind: %s" % new
    assert not half, "half-written: %s" % half
    texts = " | ".join((said or {}).get("said", [])) + " " + str((said or {}).get("imported"))
    assert FULL_WORDS.search(texts), \
        "the page did not say the store is full; it shows: %s" % texts[-1500:]


# -- updates ------------------------------------------------------------------------------------------


# The console's way to its update screen on a page this board serves: the
# system menu's Settings, then the row Updates' "Update online", each walked
# to by what the console says is highlighted (the rows above either change
# with the board, its carts and its radio).
TO_UPDATE = web_e2e.menu_pick("Settings") + web_e2e.settings_row("update_online")
OTA_VERDICT = re.compile(r"ZERO ota: (up to date|.* available|.* installs by cable|no build published|check failed)")
UPDATE_SAYS = ("window.__moyState().then(function (s) { return '%s ' + "
               "JSON.stringify({update: s.update}); })")
OTA_INSTALLS = re.compile(r"ZERO ota: (downloading|writing|installed|rebooting|image already)")


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_update_screen_shows_what_the_channel_offers_without_installing(
        zero, mirror, tmp_path):
    """Settings' Update online on the page asks the board, which looks at
    its channel and answers what it offers; the screen shows it, and
    leaving it installs nothing: the board neither downloads nor resets. On
    the C3, with one app slot, the screen says whatever the check found
    that the image goes on by cable, its A opening the install page."""
    _needs_password(zero)
    log = []

    def keep(secs=0.02):
        log.extend(_board_lines(zero, secs))

    page = zero.browser()
    steps = sign_in(zero) + [STANDS] + TO_UPDATE + [
        {"waitFor": "window.__moyState().then(function (s) { return s.screen == 'update'; })",
         "timeout": 20000}]
    out = page.run(steps, query="?handheld=1&dev=1", out=tmp_path / "update",
                   on_line=lambda _l: keep())
    end = time.monotonic() + 30
    while not any(OTA_VERDICT.search(ln) for ln in log) and time.monotonic() < end:
        keep(0.5)
    out += page.run([{"wait": 2000}, {"shot": "update"}, {"js": STATE % "UPDATE"},
                     {"js": UPDATE_SAYS % "SAYS"},
                     {"key": "Escape"}, {"wait": 1500}, {"key": "Escape"}, {"wait": 1500},
                     {"js": STATE % "LEFT"}], on_line=lambda _l: keep())
    keep(10.0)
    ota = [ln for ln in log if "ZERO ota" in ln]
    print("%s: the update screen %s (%s); the board said %s"
          % (zero.name, _tagged(out, "UPDATE"), tmp_path / "update" / "update.png", ota))
    assert (_tagged(out, "UPDATE") or {}).get("screen") == "update", out[-1500:]
    assert (_tagged(out, "LEFT") or {}).get("screen") != "update", "the screen did not close"
    assert any(OTA_VERDICT.search(ln) for ln in ota), \
        "the board did not say what its channel offers: %s" % log[-20:]
    assert not any(OTA_INSTALLS.search(ln) for ln in ota), "it installed: %s" % ota
    assert not any("ZERO serving" in ln for ln in log), "the board reset"
    says = (_tagged(out, "SAYS") or {}).get("update") or {}
    print("%s: the update screen says %s" % (zero.name, says))
    if zero.name == "c3_zero":
        # up to date it says it updates by cable; offered an image, that the
        # image goes on by cable (runtime/system/update_ui.py's CABLE_WORDS)
        assert any("cable" in ln for ln in says.get("lines", ())), says
        assert says.get("go") == "Install page", says
    else:
        assert "This board updates by" not in says.get("lines", ()), says


# -- across a reboot ----------------------------------------------------------------------------


SETTING = ("show_fps", True)     # a row of the board's system/settings
RUN_KEY = "service_run"          # its Services switches (device/zero_svc.py, ON AND OFF)
KEEP_MAIN = "function _draw()\n  cls(1)\nend\n"
KEEP_SERVICE = "-- the bench app's service: it ends at once\n"


def _forget_consent(z, ssh, app_id):
    """Take app `app_id`'s consent record out of the board's settings, so
    its next run on a page asks its first-run question: a Zero keeps the
    records its page answers (runtime/carts/moy_sync.py's key_class), and
    the give-back writes back the settings the session found. The serial
    lines the SSH sessions' ends print are read off before a REPL reads."""
    got = _setting(ssh, "consent")
    if isinstance(got, dict) and app_id in got:
        del got[app_id]
        rc, _out, err = ssh.run("settings set consent '%s'" % json.dumps(got))
        assert rc == 0, "the board kept %s's consent: %s" % (app_id, err)
    _board_lines(z, 1.5)


def _setting(ssh, key):
    rc, out, _err = ssh.run("settings get %s" % key)
    return json.loads(out) if rc == 0 and out.strip() else None


def _switch_on(app_id):
    """The steps that turn app `app_id`'s service on in the page's Settings,
    Running in the background, as a hand does (the system menu, its row, the arrow
    keys to its switch, Enter), and wait for the board to take the change.
    The walk turns at either end of the rows, for up to 20 s (a row the
    board's report adds is read in as it lands), and presses Enter only on
    the app's own switch, never on another row's; a js step's value is
    "SVCROW <the focus it ended on>"."""
    walk = ("(function () { %s; var want = %s, t0 = Date.now(), last = null, code = 275; "
            "return new Promise(function (ok) { (function step() { "
            "window.__moyState().then(function (s) { var f = (s.settings || {}).sub_focus; "
            "if (f == want) return press(13).then(function () { "
            "ok('SVCROW ' + JSON.stringify(f)); }); "
            "if (Date.now() - t0 > 20000) return ok('SVCROW ' + JSON.stringify(f)); "
            "if (f == last) code = code == 275 ? 274 : 275; "
            "last = f; press(code).then(step); }); })(); }); })()"
            % (web_e2e.PRESS_JS, json.dumps("app:%s/on" % app_id)))
    return (web_e2e.menu_pick("Settings") + web_e2e.settings_row("services")
            + [{"waitFor": "window.__moyState().then(s => (s.settings || {}).sub_focus)",
                "timeout": 10000}, ACK0, {"js": walk},
               {"waitFor": "window.__moyState().then(s => ((s.system || {}).%s || {})[%s] "
                           "=== true)" % (RUN_KEY, json.dumps(app_id)), "timeout": 10000}]
            + SYNCED)


RUN_NOW = {"js": "window.__moyState().then(s => 'RUN ' + JSON.stringify((s.system || {}).%s "
                 "|| null))" % RUN_KEY}


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_an_imported_cart_and_a_setting_survive_a_reset(zero, mirror, ssh, tmp_path):
    """A cart imported on the page, a setting changed (over SSH, the store's
    own `settings`) and the imported app's service switched on in the page's
    Settings, Running in the background (owner, 2026-12-04: the page is the Zero's
    only screen) are all there after a reset: on the board, and the cart and the
    switch in a page opened after it (/console.json, moy_webhost.StoreSystem)."""
    key, value = SETTING
    archive, folder, _c = _bench_cart(tmp_path, "keep", "Zero Bench Keep", main=KEEP_MAIN,
                                      lua=True, service=KEEP_SERVICE)
    app_id = folder[:-4]
    had, had_run = _setting(ssh, key), _setting(ssh, RUN_KEY)
    try:
        out = _browse(zero, zero.url, sign_in(zero) + _import_steps("IMPORTED")
                      + _switch_on(app_id), tmp_path / "in", env={"MOY_UPLOAD": str(archive)})
        assert folder in (_tagged(out, "IMPORTED") or ""), out[-1500:]
        row = _tagged(out, "SVCROW")
        assert row == "app:%s/on" % app_id, \
            "Settings, Running in the background showed no switch for %s: its walk ended on %r" % (app_id, row)
        run = _setting(ssh, RUN_KEY)
        assert (run or {}).get(app_id) is True, "the board took the switch: %r" % run
        rc, _o, err = ssh.run("settings set %s %s" % (key, json.dumps(value)))
        assert rc == 0, err
        zero.restart()
        rc, ls, _err = ssh.run("ls %s" % CARTS)
        assert folder.encode() in ls, "the cart is gone after the reset: %r" % ls
        assert _setting(ssh, key) == value, "the setting after the reset: %r" % _setting(ssh, key)
        assert _setting(ssh, RUN_KEY) == run, "the switch after the reset: %r" % (
            _setting(ssh, RUN_KEY),)
        with _fresh_browser(zero, tmp_path / "after") as other:
            out = other.run(sign_in(zero) + [STANDS, SHELF, RUN_NOW],
                            query="?handheld=1&dev=1")
        shelf = _tagged(out, "SHELF")
        assert shelf and folder in shelf, "the page's shelf after the reset: %s" % shelf
        assert (_tagged(out, "RUN") or {}).get(app_id) is True, \
            "the page's switch after the reset: %s" % _tagged(out, "RUN")
    finally:
        _remove(ssh, folder)
        ssh.run("settings unset %s" % key if had is None
                else "settings set %s %s" % (key, json.dumps(had)))
        ssh.run("settings unset %s" % RUN_KEY if had_run is None
                else "settings set %s '%s'" % (RUN_KEY, json.dumps(had_run)))


SSH_SWITCH = "ssh/on"            # the Services page's SSH switch (console_services.SSH)
NOTE_JS = ("window.__moyState().then(s => '%s ' + JSON.stringify({note: s.note_up, "
           "stack: s.stack, focus: (s.settings || {}).sub_focus, svc: s.svc && s.svc.board}))")
# The middle of the notification's banner, which stands BANNER_MS
# (runtime/system/notifications.py); None with none up.
NOTE_AT = ("window.__moyState().then(s => s.note_up && "
           "[s.note_up.rect[0] + (s.note_up.rect[2] >> 1), "
           "s.note_up.rect[1] + (s.note_up.rect[3] >> 1)])")
NO_MEMORY_UP = ("window.__moyState().then(s => !!(s.note_up && "
                "/not enough memory/.test(s.note_up.summary)))")


def _ssh_lines(log):
    """The board's last serial lines on SSH and its services."""
    return [ln for ln in log if re.search(r"ssh|svc|memory|restart|ZERO", ln, re.I)][-12:]


def _to_switch(key):
    """The steps that walk the open Services page's focus to switch `key`."""
    walk = ("(function () { %s; return new Promise(function (ok) { (function step(k) { "
            "window.__moyState().then(function (s) { var f = (s.settings || {}).sub_focus; "
            "if (f == %s || k > 20) return ok('SVCROW ' + JSON.stringify(f)); "
            "press(275).then(function () { step(k + 1); }); }); })(0); }); })()"
            % (web_e2e.PRESS_JS, json.dumps(key)))
    return [{"waitFor": "window.__moyState().then(s => (s.settings || {}).sub_focus)",
             "timeout": 10000}, {"js": walk}]


def _mesh_up(zero, wait_s=120):
    """Moy Mesh's service running on the board (its look), within `wait_s`."""
    end = time.monotonic() + wait_s
    while True:
        try:
            info = _svc_look(zero)[0]
        except Exception:  # noqa: BLE001 -- a board mid-reset answers nothing yet
            info = None
        if _mesh_runs(info):
            return info
        if time.monotonic() > end:
            return info
        time.sleep(5)


def _mesh_runs(info):
    return bool(info) and any(i[0] == MESH_ID and i[2] != SVC_EXITED for i in info)


MESH_DST = CARTS + "/moymesh.moy"
# The settings' SSH row written in the REPL: None takes it out.
SSH_ROW = ("import moy_docs as D\ns = D.load_system(%r)\nv = %r\nif v is None:\n"
           "    s.pop('ssh', None)\nelse:\n    s['ssh'] = v\nD.save_system(s, %r)")


def _mesh_benched(zero):
    """Moy Mesh's service brought up for a check that needs it, on a board
    where it does not run: where the store holds no Moy Mesh, the fixture
    written there (`_bench_over`) and switched on, with its scripts'
    signed chunks where this machine holds the Lua signing key
    (tools/lua_sign.py), since the C3's Python heap cannot read their text
    and its service runs there from the code area or not at all
    (firmware/esp32c3_zero/README.md); and the SSH switch turned off, since
    the server starts before the services at boot and on the C3 leaves no
    room for one (device/zero_host.py). The board reset. Answers what
    `_mesh_unbenched` puts back: (whether the folder is the bench's, the
    settings' SSH row as found)."""
    import lua_sign
    with zero.repl(clean=False) as r:
        ours = MESH_DST.rsplit("/", 1)[1] not in r.eval("__import__('os').listdir(%r)" % CARTS)
        if ours:
            _bench_over(zero, r, MESH_DST)
            files = {f: (MESH_CART / f).read_bytes() for f in os.listdir(MESH_CART)}
            m = json.loads(files["manifest.json"])
            m["moybyte"]["permissions"].append("autostart")
            files["manifest.json"] = json.dumps(m).encode()
            key = lua_sign.signing_key()
            if key is not None:
                files.update(lua_sign.signed_chunks(str(MESH_CART), key))
            r.mkdirs(MESH_DST)
            for f, data in sorted(files.items()):
                r.write(MESH_DST + "/" + f, data)
            _service_switch(r, MESH_ID, True)
        ssh = r.eval("__import__('moy_docs').load_system(%r).get('ssh')" % CARTS)
        r.run(SSH_ROW % (CARTS, False, CARTS))
    return ours, ssh


def _mesh_unbenched(zero, found):
    """The board as `_mesh_benched` found it (`found`, its answer; None:
    nothing to put back): the bench's Moy Mesh taken off, with the code
    area's extents of a cart no longer there (device/zero_host.py's
    drop_gone), and the SSH row put back. The board reset."""
    if found is None:
        return
    ours, ssh = found
    with zero.repl(clean=False) as r:
        if ours:
            r.remove(MESH_DST)
            _service_switch(r, MESH_ID, None)
            r.run("import zero_host\nzero_host.drop_gone(%r)" % CARTS)
            if not zero.kept.get(MESH_DST):
                zero.benched.discard(MESH_DST)
        r.run(SSH_ROW % (CARTS, ssh, CARTS))


SVC_EXITED = 4                   # device/zero_svc.py's SVC_EXITED
SSH_SWITCHED = ("(lambda z, s: s.switched_on(z._state['ws']))"
                "(__import__('zero_shell'), __import__('ssh_service'))")
# The board's memory floor (device/zero_shell.py's THE FLOOR), None without one.
SSH_FLOOR = "__import__('zero_shell')._free()"
# The SSH switch moved as a page's batch moves it (zero_host.keys_changed).
SSH_SWITCH_TO = ("import zero_shell\nzero_shell._state['ws'].system.rows.set('ssh', %r)\n"
                 "zero_shell.switched()")
CLICK_SHOTS = os.environ.get("MOYBYTE_CLICK_SHOTS")


@needs("headless", "lua")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_ssh_switched_on_beside_moy_mesh_says_so_and_its_notification_opens_services(
        zero, mirror, tmp_path):
    """With Moy Mesh's service running on the board, SSH switched on in the
    page's Settings, Running in the background, has no memory to start in: the page's
    notification says "Can't start SSH: not enough memory", a click on it
    opens Settings, Running in the background, whose SSH row says so beside its switch, and
    SSH switched off there leaves Moy Mesh running on the board (owner,
    2026-12-09: the person chooses what to turn off). A run with
    MOYBYTE_CLICK_SHOTS names a folder that keeps each step's page. A board
    that keeps no floor (the XIAO) refuses nothing for memory: skipped."""
    _needs_password(zero)
    if zero.peek(SSH_FLOOR) is None:
        pytest.skip("%s keeps no memory floor: SSH is never refused for memory" % zero.name)
    info = _mesh_up(zero, 5)
    found = None
    if not _mesh_runs(info):
        found = _mesh_benched(zero)
        info = _mesh_up(zero, 120)
        if not _mesh_runs(info):
            try:
                said = _svc_look(zero)[4]
            finally:
                _mesh_unbenched(zero, found)
            why = ("Moy Mesh's service does not run on %s: %s; its log %s"
                   % (zero.name, info, said))
            # Without the Lua signing key the C3 has only its scripts' text,
            # which its Python heap cannot read (_mesh_benched).
            import lua_sign
            if lua_sign.signing_key() is None:
                pytest.skip(why)
            pytest.fail(why)
    serving, _refused = zero.peek(SSH_STATE)
    if serving:
        _mesh_unbenched(zero, found)
        pytest.skip("SSH serves on %s beside Moy Mesh: nothing to refuse" % zero.name)
    was = zero.peek(SSH_SWITCHED)
    if was:
        with zero.quiet() as r:             # the check starts from it switched off
            r.run(SSH_SWITCH_TO % False)
    _board_lines(zero, 1.0)
    log = []

    def keep(_l=None):
        log.extend(_board_lines(zero))

    shots = tmp_path / "click"
    page = zero.browser()
    try:
        out = page.run(sign_in(zero) + [
            {"waitFor": "window.__moyState().then(function (s) { return !!(s.svc && "
                        "s.svc.board.indexOf('moymesh') >= 0); })", "timeout": 120000},
            {"wait": 2000}, {"page": "1_signed_in"}]
            + web_e2e.menu_pick("Settings") + web_e2e.settings_row("services")
            + _to_switch(SSH_SWITCH) + [{"wait": 800}, {"page": "2_services_before"},
                                        {"key": "Enter"},
                                        {"waitFor": NO_MEMORY_UP, "timeout": 60000},
                                        {"page": "3_notification"}, {"js": NOTE_JS % "NOTE"},
                                        # One scenario from the banner to its click: it goes
                                        # by itself, and this side reads the board's lines
                                        # between two.
                                        # Out of Services, its section and Settings.
                                        {"key": "Escape"}, {"wait": 300},
                                        {"key": "Escape"}, {"wait": 300},
                                        {"key": "Escape"}, {"wait": 300},
                                        {"js": NOTE_JS % "LEFT"},
                                        {"page": "3b_settings_left"}, {"click": NOTE_AT}],
            query="?handheld=1&dev=1", out=shots, on_line=keep, check=False)
        note = (_tagged(out, "NOTE") or {}).get("note")
        if not note or "SSH" not in note["summary"]:
            log.extend(_board_lines(zero, 2.0))
            pytest.fail("no notification of SSH refused: %s; SSH (serves, refused) on the board "
                        "%s, its switch %r; the board: %s"
                        % (_tagged(out, "NOTE"), zero.peek(SSH_STATE), zero.peek(SSH_SWITCHED),
                           _ssh_lines(log)))
        assert "STEP FAILED" not in out, "the click on the notification: %s" % out[-1500:]
        out += page.run([{"waitFor": "window.__moyState().then(s => (s.settings || {}).sub_focus)",
                          "timeout": 15000}, {"wait": 1000}, {"page": "4_services_opened"},
                         {"js": NOTE_JS % "OPENED"}]
                        + _to_switch(SSH_SWITCH) + [{"wait": 600}, {"page": "5_ssh_row"},
                                                    {"key": "Enter"}, {"wait": 3000}]
                        + SYNCED + [{"wait": 3000}, {"page": "6_ssh_off"},
                                    {"js": NOTE_JS % "AFTER"}], on_line=keep)
        left, opened = _tagged(out, "LEFT") or {}, _tagged(out, "OPENED") or {}
        assert "settings" not in (left.get("stack") or []), "Settings stayed up: %s" % left
        assert "settings" in (opened.get("stack") or []) and opened.get("focus"), \
            "the notification opened no Services page: %s" % opened
        page.leave()
        info = _mesh_up(zero)
        log.extend(_board_lines(zero, 2.0))
        ssh_now = zero.peek(SSH_SWITCHED)
        print("%s: the notification %s; Services after its click %s; after SSH off %s; "
              "Moy Mesh %s; the ssh switch %r; the board: %s"
              % (zero.name, note, opened, _tagged(out, "AFTER"), info, ssh_now,
                 _ssh_lines(log)))
        assert _mesh_runs(info), "Moy Mesh does not run after SSH off: %s" % (info,)
        assert ssh_now is False, "the SSH switch after its turn off: %r" % (ssh_now,)
    finally:
        if was:
            with zero.quiet() as r:         # the switch as the check found it
                r.run(SSH_SWITCH_TO % True)
        _mesh_unbenched(zero, found)
        if CLICK_SHOTS:
            os.makedirs(CLICK_SHOTS, exist_ok=True)
            for f in sorted(shots.glob("*.png")) if shots.exists() else ():
                shutil.copy(f, os.path.join(CLICK_SHOTS, f.name))


# What the page did while its board went away: `#s` as it changed, and an
# unload (a reload), which a reconnect must not need.
WATCH = """(function () {
  var W = window.__moyWatch = {t0: Date.now(), s: [], unload: false};
  var last = '';
  setInterval(function () { var t = document.getElementById('s').textContent;
    if (t != last) { last = t; W.s.push([Date.now() - W.t0, t]); } }, 100);
  addEventListener('pagehide', function () { W.unload = true;
    try { sessionStorage.setItem('moyWatch', JSON.stringify(W)); } catch (e) {} });
  return 'READY';
})()"""


WEB_LINE = re.compile(r"live|seal|sign|webkey|pair|ZERO|refus", re.I)


def _across(zero, ssh, tmp_path, stem, go_away):
    """The page open and signed in with a game running, `go_away()` takes
    the board from it: the page comes back to live without loading again,
    its console as it was (the game still running), its live socket open
    again, and a cart imported after it reaches the board. What `go_away`
    returned, and the page's state before and after."""
    title = "Brick Siege"
    archive, folder, content = _bench_cart(tmp_path, stem, "Zero Bench %s" % stem.title())
    done, log = [], []

    def keep(_l=None):
        log.extend(_board_lines(zero))

    page = zero.browser()
    steps = sign_in(zero) + [
        {"js": "WORKER.postMessage({t: 'open', cart: %s}), 1" % json.dumps(folder_of_title(title))},
        {"waitFor": "window.__moyState().then(function (s) { return s.cart == %s; })"
                    % json.dumps(title), "timeout": 60000},
        {"wait": 5000}, {"js": STATE % "BEFORE"},
        {"js": "window.__moyState().then(function (s) { window.__opens0 = s.live.opens; "
               "return 1; })"},
        {"js": WATCH},
    ]
    back = [
        {"waitFor": "window.__moyState().then(function (s) { return s.live.opens > "
                    "window.__opens0 && document.getElementById('s').textContent == 'live'; })",
         "timeout": 120000},
        {"wait": 5000},
        {"js": STATE % "AFTER"},
        {"js": "'WATCH ' + JSON.stringify(window.__moyWatch)"},
    ] + _import_steps("IMPORTED")
    try:
        out = page.run(steps, query="?dev=1&desktop=1", out=tmp_path / stem, on_line=keep,
                       check=False)
        if '"READY"' in out:
            done.append(go_away())
            out += page.run(back, env={"MOY_UPLOAD": str(archive)}, on_line=keep, check=False)
        before, after = _tagged(out, "BEFORE"), _tagged(out, "AFTER")
        watch = _tagged(out, "WATCH")
        log.extend(_board_lines(zero, 2.0))
        print("%s: %s: the page said %s; before %s; after %s; the board's web lines: %s"
              % (zero.name, stem, watch and watch["s"], before, after,
                 [ln for ln in log if WEB_LINE.search(ln)][-20:]))
        assert done, "the board was not taken away (the page never got READY):\n" + out[-1500:]
        assert "STEP FAILED" not in out, out[-2500:]
        assert watch and not watch["unload"], "the page loaded again"
        assert after["cart"] == before["cart"] == title and after["stack"] == before["stack"], \
            "the console is not as it was: %s -> %s" % (before, after)
        assert (after["live"] or {}).get("opens", 0) > (before["live"] or {}).get("opens", 0), \
            "the live socket did not open again: %s -> %s" % (before["live"], after["live"])
        assert not _differs(ssh, folder, content), "the cart imported after it"
        return done[0], before, after
    finally:
        _remove(ssh, folder)


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_page_reconnects_after_the_board_reboots(zero, mirror, ssh, tmp_path):
    """The board resets under an open page (_across)."""
    _across(zero, ssh, tmp_path, "reboot", zero.restart)


# A network no bench has: an Improv join to it drops the board's station
# until the join gives up and the board goes back onto its saved network
# (zero_host's ZeroBoard.join, about 15 s).
NOWHERE = ("moy-bench-nowhere", "nowhere-at-all")


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_page_reconnects_after_the_board_s_wifi_drops(zero, mirror, ssh, tmp_path):
    """The board's Wi-Fi drops under an open page and comes back, the board
    not reset (_across): over the cable, an Improv join to a network that is
    not there, which the board refuses and then rejoins its own. The page's
    live socket dropped meanwhile, and SSH answers where it answered."""
    def drop():
        st, _urls, secs, err = Z.Improv(zero.b.ser).join(*NOWHERE, timeout=120.0)
        return st, secs, err

    (st, secs, err), before, after = _across(zero, ssh, tmp_path, "wifidrop", drop)
    print("%s: the station was gone for the join's %.1f s (Improv error %r, state %r)"
          % (zero.name, secs, err, st))
    assert err == 0x03, "the join to %r answered error %r, not UNABLE" % (NOWHERE[0], err)
    assert after["live"]["drops"] > before["live"]["drops"], \
        "the page's live socket never dropped: %s -> %s" % (before["live"], after["live"])
    rc, out, _e = ssh.run("date")
    assert rc == 0, "SSH at %s after the drop: %r" % (zero.url, out)


def folder_of_title(title):
    return _folder_of(title).name


# What a page shows once another browser took its board (owner, 2026-11-25;
# worker.js TAKEN): the card says so and offers it back, its field hidden,
# and the status reads disconnected. `%s` the tag.
TAKEN_SAYS = "Another browser signed in to this console, so this one was disconnected."
DISCONNECTED = ("(function () { var b = document.getElementById('pinb'); return "
                "document.getElementById('s').textContent == 'disconnected' && !!b && "
                "b.offsetParent !== null && b.textContent == 'take it back'; })()")
TOLD = ("'%s ' + JSON.stringify({h: document.getElementById('pinh').textContent, "
        "p: document.getElementById('pinp').textContent, "
        "b: document.getElementById('pinb').textContent, "
        "f: getComputedStyle(document.getElementById('pinf')).display, "
        "s: document.getElementById('s').textContent})")
LIVE_OPEN = ("window.__moyState().then(function (s) { return !!(s.live && s.live.opens && "
             "document.getElementById('s').textContent == 'live'); })")


def _told(got):
    """What is wrong with a page's card once its board was taken, or None."""
    want = {"h": "disconnected", "p": TAKEN_SAYS, "b": "take it back", "f": "none",
            "s": "disconnected"}
    return None if got == want else "it shows %s, not %s" % (got, want)


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_second_browser_signing_in_displaces_the_first(zero, mirror, ssh, tmp_path):
    """Two browsers on one board (owner, 2026-11-25): the second pairs and
    signs in, syncs a cart and holds the live socket; the first is
    disconnected, its page says so with a button that takes the board back,
    and it does not reconnect by itself; pressed, the button takes the
    board back and the second page shows the card in turn."""
    archive, folder, content = _bench_cart(tmp_path, "second", "Zero Bench Second")
    query = "?dev=1&desktop=1"
    first = sign_in(zero) + [{"waitFor": LIVE_OPEN, "timeout": 120000}, {"js": STATE % "A_LIVE"}]
    first_told = [
        {"waitFor": DISCONNECTED, "timeout": 120000},
        {"js": TOLD % "A_TOLD"}, {"js": STATE % "A_TAKEN"}, {"shot": "a_told"},
        {"wait": 15000}, {"js": STATE % "A_STILL"},
        {"js": "window.__moyState().then(function (s) { window.__opens = s.live.opens; "
               "document.getElementById('pinb').click(); return 1; })"},
        {"waitFor": "window.__moyState().then(function (s) { return s.live.opens > "
                    "window.__opens; })", "timeout": 120000},
        {"js": STATE % "A_BACK"},
    ]
    second = sign_in(zero) + [{"waitFor": LIVE_OPEN, "timeout": 120000},
                              {"js": STATE % "B_LIVE"}] + _import_steps("B_SYNCED")
    second_told = [{"waitFor": DISCONNECTED, "timeout": 120000},
                   {"js": TOLD % "B_TOLD"}, {"shot": "b_told"}]
    page = zero.browser()
    try:
        a = page.run(first, query=query, out=tmp_path / "a", check=False)
        b = ""
        if _tagged(a, "A_LIVE"):
            with _fresh_browser(zero, tmp_path / "b", beside=True) as other:
                b = other.run(second, query=query, check=False, timeout=900,
                              env={"MOY_UPLOAD": str(archive)})
                a += page.run(first_told, check=False)
                b += other.run(second_told, check=False)
        t = {k: _tagged(a, k) for k in ("A_LIVE", "A_TOLD", "A_TAKEN", "A_STILL", "A_BACK")}
        t.update({k: _tagged(b, k) for k in ("B_LIVE", "B_SYNCED", "B_TOLD")})
        print("%s: two browsers: %s" % (zero.name, json.dumps(
            {k: (v.get("live") if isinstance(v, dict) and "live" in v else v)
             for k, v in t.items()})))
        assert t["A_LIVE"], "the first browser did not go live:\n" + a[-1500:]
        assert t["B_LIVE"], "the second browser did not sign in:\n" + b[-1500:]
        assert folder in (t["B_SYNCED"] or "") and not _differs(ssh, folder, content), \
            "the second browser's cart did not reach the board"
        assert t["A_TOLD"] and not _told(t["A_TOLD"]), \
            "the first page, its board taken: %s" % _told(t["A_TOLD"])
        opens = lambda k: ((t[k] or {}).get("live") or {}).get("opens") or 0  # noqa: E731
        assert opens("A_STILL") == opens("A_TAKEN"), \
            "the first page reconnected by itself: %s -> %s" % (opens("A_TAKEN"), opens("A_STILL"))
        assert t["A_BACK"] and opens("A_BACK") > opens("A_STILL"), \
            "the first page did not take the board back: %s" % t["A_BACK"]
        assert t["B_TOLD"] and not _told(t["B_TOLD"]), \
            "the second page, its board taken back: %s" % _told(t["B_TOLD"])
    finally:
        _remove(ssh, folder)


# -- the network: the name and the clock ---------------------------------------------------------


@needs("headless")
def test_the_board_answers_at_its_mdns_name(zero):
    """The `.local` name the board's boot line gives resolves on this
    machine's network to the address it serves at, and `/sync` answers
    there."""
    import socket
    if not zero.local:
        pytest.skip("the board's boot line names no mDNS name")
    name = zero.local.split("//", 1)[1].split("/", 1)[0]
    t = time.monotonic()
    addr = socket.getaddrinfo(name, 80, socket.AF_INET)[0][4][0]
    ms = (time.monotonic() - t) * 1000
    print("%s: %s resolves to %s in %.0f ms" % (zero.name, name, addr, ms))
    assert addr == _host(zero), (name, addr, zero.url)
    assert json.loads(_get(zero.local + "/sync")[0]).get("sync") == 1


CLOCK_SKEW_S = 10


@needs("headless")
def test_the_board_s_clock_is_set_from_the_network(zero, ssh):
    """`date` on the board is this machine's UTC to a few seconds: its clock
    was set over the network."""
    import calendar
    rc, out, err = ssh.run("date '+%Y-%m-%d %H:%M:%S'")
    now = time.time()
    assert rc == 0, err
    board = calendar.timegm(time.strptime(out.decode().strip(), "%Y-%m-%d %H:%M:%S"))
    print("%s: the board's clock is %+.1f s from this machine's" % (zero.name, board - now))
    assert abs(board - now) < CLOCK_SKEW_S, "the board says %s" % out.decode().strip()


# -- Get Carts ---------------------------------------------------------------------------

CARTS_LOG = re.compile(r"Moybyte carts|ZERO|official|Memory|Traceback|alloc", re.I)


def _browse_logged(z, steps, out, query, peek, wait_ms):
    """The suite's browser over `steps` on the board's page while the
    board's serial is read: (the page's output, scrubbed; the board's lines
    CARTS_LOG keeps; `_carts_heap` read over the REPL with the page still
    open once a board line matches the regex `peek`, within `wait_ms` of
    the steps' end, else None). A step that is a function (`_to_stop`'s) is
    called with the page and the serial's reader between the batches of
    the others. The page is left after it."""
    lines = []

    def keep(_line=None):
        lines.extend(ln for ln in _board_lines(z, 0.2) if CARTS_LOG.search(ln))

    page = z.browser()
    text, batch, first = "", [], True
    for step in list(steps) + [None]:
        if isinstance(step, dict):
            batch.append(step)
            continue
        if batch or first:
            text += page.run(batch, query=query if first else None, out=out, check=False,
                             on_line=keep)
            batch, first = [], False
        if step is not None:
            step(page, keep)
    heap, end = None, time.monotonic() + wait_ms / 1000.0
    while not any(re.search(peek, ln) for ln in lines) and time.monotonic() < end:
        keep()
    if any(re.search(peek, ln) for ln in lines):
        lines += [ln for ln in z.b.drain(2.0) if CARTS_LOG.search(ln)]
        with z.quiet() as r:
            heap = _carts_heap(r)
    text += page.run([{"shot": out.name}], check=False)
    page.leave()
    return text, lines, heap


# The page as a person opens it: not `dev`, which would also poll the board's /stamp (the moy CLI's hot reload) twice a
# second, a load no page a person opens puts on it.
GET_CARTS = "?handheld=1&cart=moybyte.get_carts.moy"
# Get Carts' shelf on the handheld page is a grid of the carts of the
# board's indexes (its release's and moybyte-org/carts'), whose order is
# theirs to change: a cart is reached by its card's stop, its folder's
# `/open`, which `__moyState`'s `input.stop` names wherever the focus rests.
STOP = "window.__moyState().then(function (s) { return 'STOP ' + JSON.stringify(s.input.stop); })"
ON_SHELF = ("window.__moyState().then(function (s) { return /\\/open$/.test(s.input.stop "
            "|| ''); })")
# The arrows a walk presses before it gives up: a shelf of forty carts.
WALK_MOST = 60


def _to_stop(want, most=WALK_MOST):
    """A step of `_browse_logged`'s: the page's focus walked by the arrows
    until it rests on stop `want`, a key at a time as a hand presses them,
    the page asked after each where its focus is: along a row one way and
    then the other, then down to the next row, the way back first. Fails
    naming the stops it passed, so a cart the shelf lacks says what it
    shows."""
    codes = {"ArrowRight": 273, "ArrowLeft": 272, "ArrowDown": 275}

    def walk(page, keep):
        def at(key=None):
            pressed = [_presses(codes[key])] if key else []
            text = page.run(pressed + [{"js": STOP}], check=False, on_line=keep, quiet=True)
            return _tagged(text, "STOP")

        here, seen, n = at(), [], 0
        ways = ["ArrowRight", "ArrowLeft"]
        while n < most:
            seen.append(here)
            for way in ways:
                went = {here}
                while here != want and n < most:
                    there, n = at(way), n + 1
                    if there in went:
                        break
                    here = there
                    went.add(here)
                    seen.append(here)
            if here == want:
                print("at %s after %d arrows" % (want, n))
                return
            there, n = at("ArrowDown"), n + 1
            if there == here:
                break
            here = there
            ways.reverse()
        pytest.fail("the focus never rested on %s; it passed %s" % (want, seen))
    return walk
# An install's wait: the page asks, and the board streams the index and
# fetches the cart over TLS at a few KB/s.
INSTALL_WAIT_MS = 75000
# A cart of moybyte-org/carts a board can take asks before it lands (Get
# Carts' consent, its focus on No): the wait for the prompt after Get.
CONSENT_WAIT_MS = 40000
NO_FOCUSED = "window.__moyState().then(function (s) { return s.input.stop == 'No'; })"
# What an install may leave of the board's internal heap below the idle
# read, after a collect with the store host stopped: the spread of a boot's
# own allocations. An install that keeps a buffer, a socket or a task's
# stack takes more.
HEAP_SPREAD = 8 * 1024
# The board's internal heap free with its page open, an install done: the
# room the next install's TLS handshake takes its 16 KB record buffer from.
PAGE_FREE = 30 * 1024


def _lora(z):
    """Whether the board's board.toml declares a LoRa radio (a `lora` row)."""
    rows = board_config.load(str(z.dir)).get("hardware", {}).get("resource", [])
    return any(r.get("name") == "lora" for r in rows)


def _keys(*keys, wait=700):
    out = []
    for k in keys:
        out += [{"key": k}, {"wait": wait}]
    return out


# What `_carts_heap` runs at the REPL (#319): a collect, the
# Python heap's own account, whose largest free run (`max free sz`, in
# blocks) the C counts from the allocation table, and the C side's heap by
# region. A probe that finds the run by allocating it can pin it: its word
# stays on the C stack the loop `quiet` resumes on, and the next read finds
# the heap full.
CARTS_HEAP = ("import gc, micropython, esp32\ngc.collect()\nmicropython.mem_info()\n"
              "print('IDF', esp32.idf_heap_info(%d))" % Z.INTERNAL_HEAP)


def _carts_heap(r, folder=None):
    """(internal free, internal largest, internal low-water since the boot,
    Python heap free, its largest run) bytes after a collect, and whether
    `folder` is in the store, over the raw REPL `r`."""
    said = r.run(CARTS_HEAP)
    regions = [h for h in ast.literal_eval(re.search(r"^IDF (.*)$", said, re.M).group(1)) if h]
    free, big = Z.internal_heap(regions)
    py = int(re.search(r"GC: total: \d+, used: \d+, free: (\d+)", said).group(1))
    run = int(re.search(r"max free sz: (\d+)", said).group(1)) * 16
    there = folder is None or folder in r.eval("__import__('os').listdir(%r)" % CARTS)
    return free, big, sum(h[3] for h in regions), py, run, there


def _py_grows(r):
    """The bytes the Python heap can still take in a new area (mem_info's
    `max new split`): the XIAO's grows into PSRAM, the C3's is one block
    that never grows (its README), and only a heap that cannot grow is held
    to the twin's floor (zero_glass.IDLE_PY_FREE)."""
    said = r.run("import micropython\nmicropython.mem_info()")
    m = re.search(r"max new split: (\d+)", said)
    return int(m.group(1)) if m else 0


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_get_carts_installs_and_reinstalls_on_the_board(zero, mirror, ssh, tmp_path):
    """The page's Get Carts asks the board to install an official cart that
    is not on it, to remove a cart the flash installed and get it back, and
    to Get Moy Mesh from moybyte-org/carts, which requires the LoRa radio:
    the two land, and Moy Mesh lands on a board with a `lora` row and is
    refused, nothing written, on one without; the board's internal heap
    after each is the idle one's, give or take HEAP_SPREAD (no install keeps
    RAM), the three on one boot and each heap read with the host's loop
    paused (`quiet`). Calc's own files are written back at the end, as the
    release's copy the page got may differ from the one the flash put
    there."""
    _needs_password(zero)
    calc = CARTS + "/moybyte.calc.moy"
    if _lora(zero):
        _forget_consent(zero, ssh, MESH_ID)       # Moy Mesh's Get asks before it lands
    with zero.quiet() as r:
        if _lora(zero) and MESH_DST not in zero.benched:
            _bench_over(zero, r, MESH_DST)        # the owner's copy, where the install is no newer
        idle = _carts_heap(r)
        grows = _py_grows(r)
        kept = {p: r.read(p) for p, size in r.tree(calc).items() if size >= 0}
    print("idle: internal %d free, %d largest, %d low-water; Python heap %d free, "
          "%d largest run; it grows by %d" % (idle[:5] + (grows,)))
    assert grows >= Z.IDLE_PY_FREE or idle[3] >= Z.IDLE_PY_FREE, (
        "the idle Python heap has %d bytes free, under the %d the host's twin plays "
        "an install in (tests/test_zero_heap.py): the host made more resident"
        % (idle[3], Z.IDLE_PY_FREE))
    sessions = [        # (name, folder, keys, whether it lands)
        ("bullet_storm", "moybyte.bullet_storm.moy",
         _keys("Enter", "Enter", wait=1500), True),
        ("calc", "moybyte.calc.moy",
         _keys("Enter", wait=1500) + _keys("ArrowLeft", "Enter", "ArrowRight")
         + _keys("Enter", wait=8000) + [{"shot": "calc_removed"}]
         + _keys("Enter", "Enter", wait=1500), True),
        ("moy_mesh", "moymesh.moy",
         _keys("Enter", "Enter", wait=1500)
         + ([{"waitFor": NO_FOCUSED, "timeout": CONSENT_WAIT_MS}] + _keys("ArrowRight", "Enter", wait=1500)
            if _lora(zero) else []), _lora(zero)),
    ]
    try:
        for name, folder, keys, lands in sessions:
            steps = sign_in(zero) + [{"waitFor": ON_SHELF, "timeout": 90000}, {"wait": 2000},
                                     _to_stop(folder + "/open")] + keys
            _out, lines, page = _browse_logged(zero, steps, tmp_path / name, GET_CARTS,
                                               r"official: install %s " % re.escape(folder),
                                               INSTALL_WAIT_MS)
            print("%s: the board's lines:\n  %s" % (name, "\n  ".join(lines)))
            if page is not None:
                print("%s, the page open: internal %d free, %d largest, %d low-water; "
                      "Python heap %d free, %d largest run" % ((name,) + page[:5]))
                zero.take("zero python largest run, %s just installed" % name, page[4] / 1024.0)
            done = [ln for ln in lines if "official: install %s " % folder in ln]
            with zero.quiet() as r:
                heap = _carts_heap(r, folder)
                newer = _updated(zero, r, r.tree(CARTS + "/" + folder)) if heap[5] else []
            print("%s: internal %d free, %d largest, %d low-water; Python heap %d free, "
                  "%d largest run; landed %s" % ((name,) + heap))
            zero.take("zero internal free after %s" % name, heap[0] / 1024.0)
            zero.take("zero internal largest after %s" % name, heap[1] / 1024.0)
            refused = bool(done) and done[-1].endswith(" idle") and any(
                "%s stopped" % folder in ln for ln in lines)
            if lands:
                assert done and done[-1].endswith(" done"), \
                    "%s: the board did not install it: %s" % (name, lines[-8:])
                assert heap[5], "%s: the board said done but its store has no %s" % (
                    name, folder)
                if newer:
                    # the release's copy is a newer version than the start's: an
                    # update the give-back keeps; the same version (another
                    # build of it) is written back from the bench
                    zero.benched.discard(CARTS + "/" + folder)
            else:
                assert refused, \
                    "%s: the board did not stop it at the prompt: %s" % (name, lines[-8:])
                assert not heap[5], "%s: refused, yet the store has %s" % (name, folder)
            assert page[0] >= PAGE_FREE, \
                "%s: the board's internal heap is %d bytes free with its page open" % (
                    name, page[0])
            assert heap[0] >= idle[0] - HEAP_SPREAD, \
                "%s: the board's internal heap is %d bytes free after it, %d idle" % (
                    name, heap[0], idle[0])
    finally:
        with zero.repl() as r:
            if kept:
                r.remove(calc)
                for p, data in sorted(kept.items()):
                    r.mkdirs(p.rsplit("/", 1)[0])
                    r.write(p, data)


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_page_has_the_devices_its_board_relays(zero, mirror, tmp_path):
    """The page's live socket names the device kinds the board relays
    (native/moy_kernel/moy_dev_kinds.h's THE RELAY): LoRa where board.toml
    has a `lora` row, nothing where it has none, and the page's console
    lists exactly those as its device APIs (what an install check reads)."""
    _needs_password(zero)
    st = ("window.__moyState().then(function (s) { return 'KINDS ' + JSON.stringify("
          "{devs: s.devs}); })")
    out = _browse(zero, zero.url, sign_in(zero) + [STANDS, {"js": st}],
                  tmp_path / "kinds", query="?dev=1&desktop=1")
    got = _tagged(out, "KINDS")
    assert got is not None, out[-2000:]
    if _lora(zero):
        assert got["devs"] and got["devs"]["kinds"] == 1, got
    else:
        assert got["devs"] is None, got


MESH = "moymesh.moy"
MESH_STATE = ("window.__moyState().then(function (s) { return '%s ' + JSON.stringify({cart: "
              "s.cart, devs: s.devs, card: s.card, error: s.cart_error, live: s.live && "
              "{opens: s.live.opens, rtt: s.live.rtt}, pins: !!(s.gpio && s.gpio.live)}); })")


def _radio(r):
    """(the live socket's device rows open, the calls it served, the writes a
    device took, the records and events it pushed; the LoRa radio's owner)
    over the raw REPL `r`."""
    live = r.eval("__import__('moy_net').live_stats()")
    return tuple(live[10:14]) + (r.eval("__import__('moy_lora').owner()"),)


@needs("headless")
@check("lora")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_moy_mesh_holds_the_board_s_radio_from_the_page(zero, mirror, ssh, tmp_path):
    """Moy Mesh, which the Get Carts test above installed on a board with a
    `lora` row, opened on the page: its service holds the board's radio over
    the live socket's device channel (native/moy_net/moy_live_dev.c), so the
    board's process for the page holds the radio and its driver took the
    node's announce; the page's end gives the radio back. The board's rows
    open are the page's: its cart's (`devs.rows`) and, on a board that relays
    its pins to its page (moy_live_dev.c's THE PINS), the pins row every page
    holds while its socket is open (`gpio.live`). The device channel
    call's round trip is the page's echo's (the same socket and task). This
    is the page's own service, on a board that runs none for the app: the
    copy Get Carts installed is the release's, which asks no `autostart`
    (the window test's bench copy adds it and switches the service on), and
    a copy that asks it, or a switch, loses it here and the board starts
    again without it."""
    if not _lora(zero):
        pytest.skip("%s has no LoRa radio (no `lora` row)" % zero.name)
    _needs_password(zero)
    manifest = CARTS + "/" + MESH + "/manifest.json"
    with zero.quiet() as r:
        if MESH not in r.eval("__import__('os').listdir(%r)" % CARTS):
            pytest.skip("Moy Mesh is not on %s (the Get Carts test installs it)" % zero.name)
        m = json.loads(r.read(manifest))
        on = r.eval("(__import__('moy_docs').load_system(%r) or {}).get('service_run', {}).get(%r)"
                    % (CARTS, MESH_ID))
    perms = m["moybyte"]["permissions"]
    if "autostart" in perms or on is not None:
        with zero.repl() as r:
            if "autostart" in perms:
                zero.edited.setdefault(manifest, r.read(manifest))
                perms.remove("autostart")
                r.write(manifest, json.dumps(m).encode())
            _service_switch(r, MESH_ID, None)
    _forget_consent(zero, ssh, MESH_ID)
    with zero.quiet() as r:
        before = _radio(r)
    assert before[4] == 0, "the board's radio is held before the page opens: %r" % (before,)
    steps = sign_in(zero) + [
        {"js": "WORKER.postMessage({t: 'open', cart: %s}), 1" % json.dumps(MESH)},
        # its first run asks: the card names the radio, No focused; Open
        # records the consent and runs it
    ] + card_up("/LoRa/") + [
        {"js": "cv.focus(), 'focused'"}, {"key": "ArrowRight"}, {"wait": 300},
        {"key": "Enter"},
        {"waitFor": "window.__moyState().then(function (s) { return !!(s.devs && "
                    "s.devs.rows >= 1 && s.devs.down >= 3); })", "timeout": 60000},
        {"wait": 8000},
        {"js": MESH_STATE % "MESH"},
    ]
    held = None
    with _fresh_browser(zero, tmp_path / "mesh") as b:
        out = b.run(steps, query="?dev=1&desktop=1", check=False)
        if _tagged(out, "MESH"):
            with zero.quiet() as r:
                held = _radio(r)
    got = _tagged(out, "MESH")
    # the board's session ends with the page's socket
    end = time.monotonic() + 20
    while True:
        with zero.quiet() as r:
            after = _radio(r)
        if (after[0] == 0 and after[4] == 0) or time.monotonic() > end:
            break
        time.sleep(2)
    print("Moy Mesh on the page: %s\nthe board before %s, while open %s, after %s"
          % (got, before, held, after))
    assert got and got["cart"] == "Moy Mesh", "Moy Mesh did not open:\n" + out[-3000:]
    assert got["devs"]["opens"] >= 1 and got["devs"]["rows"] >= 1, got
    rows = got["devs"]["rows"] + (1 if got.get("pins") else 0)
    assert held is not None and held[0] == rows, \
        "the board holds %r rows for the page's %d (its cart's and its pins row)" % (
            held and held[0], rows)
    assert held[4] != 0, "the radio has no owner while the page holds it"
    assert held[2] > before[2], "the radio took no packet from the page (its announce)"
    assert after[0] == 0 and after[4] == 0, "the page's end left the radio held: %r" % (after,)
    d = got["devs"]
    if d.get("timed"):
        zero.take("zero device call round trip mean", d["rtt_sum_us"] / d["timed"] / 1000.0)
        print("a device call's round trip at the page, over %d calls: min %.1f, mean %.1f, "
              "max %.1f ms" % (d["timed"], d["rtt_min_us"] / 1000.0,
                               d["rtt_sum_us"] / d["timed"] / 1000.0, d["rtt_max_us"] / 1000.0))
    if got["live"] and got["live"]["rtt"]:
        med, p90 = Z.rtt(got["live"]["rtt"])
        zero.take("zero live rtt median with the radio", med, got["live"]["rtt"])
        print("the socket's round trip with the radio held: median %.1f ms, p90 %.1f ms"
              % (med, p90))


# -- the system carts, by title (the pair stage's match takes them) -------------------


def _folder_of(title):
    for d in sorted((ROOT / "system_carts").glob("*.moy")):
        with open(d / "manifest.json") as f:
            if json.load(f).get("title") == title:
                return d
    raise AssertionError("no system cart titled %r" % title)


# -- a session soak ---------------------------------------------------------------------------------


# The soak is the suite's own run (test_zy_the_suite_keeps_the_board_s_ram)
# unless MOYBYTE_ZERO_SOAK_S asks for a long one by hand (owner, 2026-11-27,
# #351). How long a long one runs, and how far the board's internal RAM may fall
# across it before it is a leak: free, read in an SSH session each round
# (the best of the last three rounds against the first, Z.drift), and the
# largest block over the cable at the start and the end (the host stopped,
# its heap collected, so what a round leaves held shows). Calibrated on the
# C3 (2026-11-25): a round's reading moves by a few KB with what the board
# is doing as `free` runs; a leak of a sign-in or a sync is a fall that
# keeps on round after round.
SOAK_S = int(os.environ.get("MOYBYTE_ZERO_SOAK_S") or 0)
SOAK_FREE_BAND = 6 * 1024
SOAK_LARGEST_BAND = 8 * 1024
# ...and the heaps as each round leaves them, read on the serving board with
# nothing reset (`look`). The Python heap is the one the store host's rules
# shape (device/zero_host.py, THE HEAP'S SHAPE; tests/test_zero_heap.py holds
# them on a host): no module imported after the start, no more held than
# SOAK_PY_KEPT over the first look, and no more than SOAK_PY_TORN of what is
# free outside its largest run. The C side's largest block is held to the
# first round's within SOAK_LARGEST_BAND, round by round.
SOAK_PY_KEPT = 2 * 1024
SOAK_PY_TORN = 6 * 1024


@needs("headless")
@pytest.mark.skipif(not SOAK_S, reason="MOYBYTE_ZERO_SOAK_S not set (a long soak, by hand)")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_zy_a_session_soak_keeps_the_board_s_ram(zero, mirror, ssh, tmp_path):
    """MOYBYTE_ZERO_SOAK_S seconds of what a person does, round after round:
    a new browser loads the page and signs in, reloads it, syncs a cart,
    opens Get Carts and leaves it; an SSH session runs a few commands. The
    board's internal RAM is read each round and must not keep falling."""
    free0, big0 = _heap(zero, "before the soak")
    looks = [zero.look()]
    archive, folder, _c = _bench_cart(tmp_path, "soak", "Zero Bench Soak")
    steps = sign_in(zero) + [*RELOAD, {"wait": 3000}, LIVE_NOW] + \
        _import_steps("IMPORTED") + _get_carts_steps() + \
        [{"js": "location.search = '?handheld=1&dev=1', 1"}, {"wait": 3000}, LIVE_NOW]
    rounds, frees, log = [], [], []
    t0 = time.monotonic()
    try:
        while time.monotonic() - t0 < SOAK_S or len(rounds) < 3:
            n = len(rounds) + 1
            r0 = time.monotonic()
            with _fresh_browser(zero, tmp_path / ("round%d" % n)) as b:
                out = b.run(steps, query="?handheld=1&dev=1", env={"MOY_UPLOAD": str(archive)},
                            on_line=lambda _l: log.extend(_board_lines(zero)))
            assert folder in (_tagged(out, "IMPORTED") or ""), out[-1500:]
            _get_carts_listed(zero, out, log[-40:])
            t, free = _session(ssh, zero)
            assert free is not None, "free said no internal row: %r" % t.since(0)[-300:]
            try:
                for cmd in ("ls %s" % CARTS, "df", "date", "cat %s/%s/manifest.json"
                            % (CARTS, folder)):
                    assert t.command(cmd) is not None, "%s: %r" % (cmd, t.since(0)[-300:])
                _still_up(zero, t)
            finally:
                t.close()
            _remove(ssh, folder)
            frees.append(free)
            rounds.append(time.monotonic() - r0)
            looks.append(zero.look())
            print("%s soak round %d (%.0f s): internal RAM free in SSH %.1f KB; left with "
                  "python free %d, largest run %d; internal free %d, largest block %d, "
                  "low-water %d" % ((zero.name, n, rounds[-1], free / 1024.0)
                                    + looks[-1]["py"] + looks[-1]["idf"]))
    finally:
        _remove(ssh, folder)
    free1, big1 = _heap(zero, "after the soak")
    drop, past = Z.drift(frees, SOAK_FREE_BAND)
    print("%s soak: %d rounds in %.0f s; free in SSH by round (KB) %s, fell %.1f KB "
          "(band %.1f); over the cable free %.1f -> %.1f KB, largest %.1f -> %.1f KB "
          "(band %.1f)" % (zero.name, len(rounds), time.monotonic() - t0,
                           [round(f / 1024.0, 1) for f in frees], drop / 1024.0,
                           SOAK_FREE_BAND / 1024.0, free0 / 1024.0, free1 / 1024.0,
                           big0 / 1024.0, big1 / 1024.0, SOAK_LARGEST_BAND / 1024.0))
    assert not past, "free internal RAM kept falling: %s" % frees
    for n, seen in enumerate(looks[1:], 1):
        new = sorted(set(seen["modules"]) - set(looks[0]["modules"]))
        assert not new, "round %d imported %s: a module made for good mid-session" % (n, new)
        free, run = seen["py"]
        assert looks[0]["py"][0] - free <= SOAK_PY_KEPT, \
            "round %d left the Python heap %d bytes shorter than the start" % (
                n, looks[0]["py"][0] - free)
        assert free - run <= SOAK_PY_TORN, \
            "round %d left %d bytes of the Python heap free, the largest run of them %d" % (
                n, free, run)
        assert looks[1]["idf"][1] - seen["idf"][1] <= SOAK_LARGEST_BAND, \
            "round %d left the largest internal block %d bytes under the first round's" % (
                n, looks[1]["idf"][1] - seen["idf"][1])
    assert big0 - big1 <= SOAK_LARGEST_BAND, \
        "the largest block fell %.1f KB over the soak" % ((big0 - big1) / 1024.0)
    assert free0 - free1 <= SOAK_FREE_BAND, \
        "free internal RAM fell %.1f KB over the soak" % ((free0 - free1) / 1024.0)


# -- works offline -----------------------------------------------------------------------------


# Settings' "Works offline" row (firmware/web_runner/offline_link.py), walked
# to as a hand does and pressed.
TO_OFFLINE = web_e2e.menu_pick("Settings") + web_e2e.settings_row("offline")
OFFLINE_MS = 300000          # the add-on's download and install, on the bench network


def _local_is(zero, want, ms=OFFLINE_MS):
    """Waits until GET /sync's `local` is `want`: True when it is."""
    t0 = time.time()
    while (time.time() - t0) * 1000 < ms:
        try:
            if json.loads(_get(zero.url + "/sync")[0]).get("local") == want:
                return True
        except (OSError, ValueError):
            pass
        time.sleep(3)
    return False


@needs("headless")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_works_offline_installs_the_console_and_remove_takes_it_back(zero, mirror, tmp_path):
    """On a board whose console is online and which has an updater (the
    XIAO), Settings' Works offline is the owner's choice (owner,
    2026-11-26): pressed, the board keeps the choice and its add-on step asks
    its release's signed index for the add-on its image fits, which a
    worktree's image finds none of, so the one its build made goes in over
    the cable as `tools/board.py BOARD addon` puts it (the download is the
    step's own, tests/test_web_addon.py). Through the restart the choice
    holds, the board serves its own pack, and a fresh browser that reaches
    the board alone (`_offline_flags`) boots the console from it. Pressed again,
    the add-on goes and `/sync` says so."""
    if not zero.online or zero.name != "xiao_zero":
        pytest.skip("Works offline is the XIAO's: an online console with an updater")
    _needs_password(zero)
    if zero.peek("[n for n in __import__('os').listdir(%r) if n.startswith('web_console_')]" % CARTS):
        pytest.skip("this board holds a copy: its owner's, left alone")
    assert json.loads(_get(zero.url + "/sync")[0])["local"] == 0
    # The room the board asks for (device/zero_offline.py, Offline.choose):
    # the pack and its files, past what the store keeps free for its seed.
    need = os.path.getsize(zero.pack) + ZH["ADDON_FILES"]
    bs, blocks = zero.peek("(lambda s: (s[0], s[3]))(__import__('os').statvfs(%r))" % CARTS)
    room = bs * blocks - ZH["SEED_RESERVE"]
    if room < need:
        out = _browse(zero, zero.url, sign_in(zero) + [STANDS] + TO_OFFLINE
                      + [{"wait": 8000}], tmp_path / "refused")
        assert re.search(r'ROW \\"offline', out), out[-1500:]
        assert not zero.peek("__import__('zero_offline').chosen()"), \
            "the board kept the choice of a console its store has no room for"
        pytest.skip("%s's store has %d KB for the add-on's %d KB: the board refuses it, "
                    "and keeps no choice" % (zero.name, room // 1024, need // 1024))
    log = []
    out = _browse(zero, zero.url, sign_in(zero) + [STANDS] + TO_OFFLINE + [{"wait": 8000}],
                  tmp_path / "install", on_line=lambda _l: log.extend(_board_lines(zero)))
    assert re.search(r'ROW \\"offline', out), out[-1500:]
    log.extend(_board_lines(zero, 3.0))
    said = [ln for ln in log if "release:" in ln]
    print("%s: Works offline: %s" % (zero.name, said[-4:]))
    assert any("bringing the browser console add-on" in ln for ln in said), log[-12:]
    import board_flash
    (tmp_path / "addon").mkdir()
    folder = board_flash.addon_folder(zero.dir, str(tmp_path / "addon"))
    with zero.repl() as r:
        assert r.eval("__import__('zero_offline').chosen()"), "the board kept the choice"
        r.put_folder(folder, CARTS + "/" + os.path.basename(folder))
    assert _local_is(zero, 1, 120000), "the board never served its own copy"
    steps = sign_in(zero) + [{"waitFor": BOOTED, "timeout": 120000},
                             {"js": "'BOOT ' + JSON.stringify({boot: window.moyBoot || null})"}]
    with _fresh_browser(zero, tmp_path / "offline", flags=_offline_flags(zero)) as b:
        out = b.run(steps, query="?handheld=1&dev=1")
    boot = _tagged(out, "BOOT")
    print("%s: the console from the board with no mirror: %s" % (zero.name, boot))
    assert boot and boot["boot"] and boot["boot"]["from"] == "board", boot
    out = _browse(zero, zero.url, sign_in(zero) + [STANDS] + TO_OFFLINE + [{"wait": 8000}],
                  tmp_path / "remove")
    assert re.search(r'ROW \\"offline', out), out[-1500:]
    assert _local_is(zero, 0, 60000), "the add-on stayed on the board"


# -- the memory cycle -------------------------------------------------------------------------


ECHO_CART = ROOT / "tests" / "fixtures" / "apps" / "echo_lua.moy"
ECHO = "echo_lua.moy"
XIP_CART = ROOT / "tests" / "fixtures" / "elf" / "elf_xip.moy"
XIP_FILE = STORE + "/leak_cycle.elf"
XIP_KEY = "leak.cycle/main.elf"
# Seconds a service runs between its start and its stop.
SERVICE_SECS = 3.0
# One memory read: the store host's loop stopped (Zero.quiet), its heap
# collected; internal RAM and PSRAM as (free, largest, low-water), each heap
# region's own summed, None where there is none.
LEAK_READ = (
    "def _leak_read():\n"
    " import gc, esp32\n"
    " gc.collect()\n"
    " def k(caps):\n"
    "  r = [x for x in esp32.idf_heap_info(caps) if x]\n"
    "  return (sum(x[1] for x in r), max(x[2] for x in r), sum(x[3] for x in r)) if r else None\n"
    " try:\n"
    "  import moy_code\n"
    "  c = moy_code.stats()\n"
    " except (ImportError, AttributeError):\n"
    "  c = None\n"
    " try:\n"
    "  import moycore\n"
    "  v = moycore.svc_budget()[1]\n"
    " except (ImportError, AttributeError):\n"
    "  v = None\n"
    " return (gc.mem_free(), gc.mem_alloc(), k(%d), k(0x400), c, v)\n"
    "print('LEAKREAD', repr(_leak_read()))\n"
    "del _leak_read\n" % Z.INTERNAL_HEAP)


def _leak_look(zero):
    """{name: metric} of perf_drift.CYCLE's figures a Zero has, KiB."""
    import perf_pass
    with zero.quiet() as r:
        said = r.run(LEAK_READ)
    py_free, py_live, internal, psram, code, lua = ast.literal_eval(
        re.search(r"^LEAKREAD (.*)$", said, re.M).group(1))

    def kib(v, better=perf_pass.HIGHER):
        return perf_pass.metric(None if v is None else v / 1024.0, "KiB", better, n=1)
    out = {"heap gc held": kib(py_free + py_live, perf_pass.LOWER),
           "heap gc live": kib(py_live, perf_pass.LOWER),
           "lua heap services": kib(lua, perf_pass.LOWER)}
    for heap, got in (("sram", internal), ("psram", psram)):
        for i, what in enumerate(("free", "largest", "low")):
            out["heap %s %s" % (heap, what)] = kib(None if got is None else got[i])
    for key in ("used", "held", "free", "python", "lua", "aot", "elf"):
        out["code " + key] = kib(None if code is None else code[key],
                                 perf_pass.HIGHER if key == "free" else perf_pass.LOWER)
    return out


def _zero_cycle(zero, runtime, open_close):
    """`open_close` once to warm it, then perf_pass.CYCLES times, the
    memory read after the first and after each: the runtime's `leak `
    metrics into the record, and what it left past a floor."""
    import perf_drift
    import perf_pass
    open_close()
    reads = [_leak_look(zero)]
    for _ in range(perf_pass.CYCLES):
        open_close()
        reads.append(_leak_look(zero))
    zero.leaks.update(perf_drift.cycle_metrics(runtime, reads))
    zero.conditions.setdefault("cycles", {})[runtime] = {"n": perf_pass.CYCLES}
    over = perf_drift.cycle_over(reads)
    if over:
        zero.conditions.setdefault("cycle_over", {})[runtime] = over
        zero.conditions.setdefault("cycle_trace", {})[runtime] = perf_drift.cycle_trace(
            reads, [o[0] for o in over])
    print("%s %s cycle: %s" % (zero.name, runtime, ", ".join(
        "%s %+.1f" % (n, v) for n, v in perf_drift.cycle_moves(reads).items()
        if v is not None)))
    return over


def _absent(zero, runtime, why):
    import perf_drift
    zero.leaks.update(perf_drift.cycle_metrics(runtime, []))
    zero.conditions.setdefault("cycle_absent", {})[runtime] = why


SERVICES = "__import__('zero_host').SERVICES[0]"


def _tagged_eval(zero, expr):
    """`expr` evaluated with the host's loop stopped, read back from its own
    tagged line: a start or a stop logs on the same serial."""
    with zero.quiet() as r:
        said = r.run("print('VAL', repr(%s))" % expr)
    return ast.literal_eval(re.search(r"^VAL (.*)$", said, re.M).group(1))


def _echo_room(zero, app_id):
    """Why the services host would refuse the Echo service at the idle board
    (zero_svc.Services.room: its budget, and on the C3 the page's floor
    beside it), or None."""
    return _tagged_eval(
        zero, "(lambda s: [s.room(__import__('zero_svc').need(m, s.svc.svc_budget()[0])) "
              "for a, _f, m in s.installed() if a == %r][0])(%s)" % (app_id, SERVICES))


def _echo_open_close(zero, app_id):
    """The Echo service started by hand, run SERVICE_SECS and stopped, its
    end reaped by the store host's turns."""
    pid = _tagged_eval(zero, "%s.start_by_hand(%r)" % (SERVICES, app_id))
    assert pid, "the Echo service did not start: %r" % (
        _tagged_eval(zero, "%s.refused" % SERVICES),)
    time.sleep(SERVICE_SECS)
    _tagged_eval(zero, "%s.stop(%r)" % (SERVICES, app_id))
    end = time.monotonic() + 20
    while _tagged_eval(zero, "%r in [i[0] for i in %s.info()]" % (app_id, SERVICES)):
        assert time.monotonic() < end, "the Echo service did not end after its stop"
        time.sleep(1)


def _xip_open_close(zero, at):
    """The module started where it lies, its main run once, stopped."""
    status, out = _tagged_eval(zero, "(lambda x: (lambda h: (x.main(h, ['xip']), x.stop(h))[0])"
                            "(x.start(%d)))(__import__('moy_xip'))" % at)
    assert status is not None and b"made 42" in out, (status, out)


@needs("headless")
def test_a_zero_s_runtimes_started_and_stopped_leave_no_memory_behind(zero, tmp_path):
    """The consoles' memory cycle (test_perf_memory_cycle) on a Zero: the
    runtimes the board runs (an app's Lua service; a C module in place
    where the image has `moy_xip`), each started and stopped
    perf_pass.CYCLES times after one that warms it, every memory read after
    each, and each figure's leak (its last read less the best) within its
    floor (tools/perf_drift.py's CYCLE); the leaks join the record, gated by
    the board's history. Python and compiled carts play in the page, never
    on a Zero: both read None."""
    _absent(zero, "python", "a Zero runs no Python cart: its page plays them")
    _absent(zero, "wasm", "a Zero runs no compiled cart: its page plays them")
    over = {}
    if not glass.has("lua"):
        _absent(zero, "lua", "the image runs no Lua services")
    else:
        dst = CARTS + "/" + ECHO
        # SSH switched off for the cycle where it is on, and back after: SSH
        # or a service is a C3's choice, and a server switched off keeps its
        # memory until the next boot (device/zero_shell.py, switched), so the
        # switch is set before the reset that makes the services host
        with zero.repl(clean=False) as r:
            ssh_was = r.eval("__import__('moy_docs').load_system(%r).get('ssh')" % CARTS)
            if ssh_was is not False:
                r.run(SSH_ROW % (CARTS, False, CARTS))
            r.mkdirs(dst)
            for f in sorted(os.listdir(ECHO_CART)):
                data = (ECHO_CART / f).read_bytes()
                if f == "manifest.json":
                    # the service entry a Zero's services host starts
                    # (zero_svc.entry_of): its main
                    m = json.loads(data)
                    m["moybyte"]["entries"] = {"service": m["main"]}
                    data = json.dumps(m).encode()
                r.write(dst + "/" + f, data)
        try:
            # the board reset (the REPL's end): its services host made at the
            # start for the app that declares one
            ids = _tagged_eval(zero, "[a for a, f, _m in %s.installed() if f.endswith(%r)]"
                               % (SERVICES, ECHO))
            assert ids, "the services host does not list the Echo app"
            refused = _echo_room(zero, ids[0])
            assert not refused, "%s refuses a service at its idle: %s" % (zero.name, refused)
            got = _zero_cycle(zero, "lua", lambda: _echo_open_close(zero, ids[0]))
            if got:
                over["lua"] = got
        finally:
            with zero.repl(clean=False) as r:
                if ssh_was is not False:
                    r.run(SSH_ROW % (CARTS, ssh_was, CARTS))
                r.remove(dst)
    with zero.quiet() as r:
        has_xip = "XIP 1" in r.run("try:\n import moy_xip\n print('XIP 1')\n"
                                   "except ImportError:\n print('XIP 0')\n")
    from tools import elf_cart, wasm_module
    chip = board_config.load(str(zero.dir))["board"]["chip"]
    if not has_xip:
        _absent(zero, "elf", "no in-place loader (moy_xip) in this image")
    elif wasm_module.signing_key() is None:
        _absent(zero, "elf", "neither $MOYBYTE_BENCH_KEYS nor $MOYBYTE_OTA_SIGNING_KEY names a key")
    elif not elf_cart.available(chip):
        _absent(zero, "elf", "no %s toolchain for native modules" % chip)
    else:
        built = elf_cart.build(str(XIP_CART), str(tmp_path / "elf_xip.moy"), [chip])[chip]
        with zero.quiet() as r:
            r.write(XIP_FILE, open(built, "rb").read())
            at = r.eval("__import__('moy_code').put_file(__import__('moy_code').ELF, %r, 1, %r)"
                        % (XIP_KEY, XIP_FILE))
        try:
            got = _zero_cycle(zero, "elf", lambda: _xip_open_close(zero, at))
            if got:
                over["elf"] = got
        finally:
            with zero.quiet() as r:
                r.eval("__import__('moy_code').drop(%d)" % at)
                r.remove(XIP_FILE)
    import perf_drift
    assert not over, "left behind by a runtime's start and stop: " + perf_drift.cycle_text(over)


# -- the suite's heap trace -------------------------------------------------------------------


# How far a stretch's largest internal block may fall in the suite's trace,
# in the figure's own steps: ESP-IDF's heap reports its largest free block
# rounded down to the allocator's size class, sixteen to a power of two in a
# region of up to 256 KB (tlsf_fit_size: 2 KB at the C3's 62 KB, 8 KB at the
# XIAO's 152 KB). Nothing the board keeps is made mid-session (the C3
# README's No PSRAM paragraph; a connection's control block is a slot of the
# image), so what a look right after a test still finds live is a sign-in's
# PAKE worker, ended 10 s after its last, which the drift's best of three
# looks carries. A block kept in the middle of the run halves it; one kept
# at its edge moves the figure a step at most. On a C3 diagnostic image
# whose walks named every block made after the boot (two full runs,
# 2026-11-28) no stretch's figure fell at all, so the band is one step,
# which a block kept in the run's middle passes many times over. A leak
# keeps memory, which the free figure holds to SOAK_FREE_BAND.
SUITE_LARGEST_STEPS = 1


def _largest_band(figure):
    """SUITE_LARGEST_STEPS of the largest-block figure's steps at `figure`."""
    return SUITE_LARGEST_STEPS * (1 << (figure.bit_length() - 1)) // 16 if figure > 0 else 0


STUCK_TURN = ("import zero_host\n"
              "def _stuck():\n"
              "    while True:\n"
              "        pass\n"
              "zero_host._TURN[0] = _stuck\n"
              "zero_host.pump()\n")


@needs("headless")
def test_zx_a_turn_that_never_ends_restarts_the_board(zero):
    """The serving loop feeds the kernel's task watchdog once a turn
    (zero_host.pump, #371): the loop the suite ran this far was watched,
    its longest gap under the timeout, and a turn that never ends panics the
    board into a crash record naming the watchdog and a restart that serves
    again."""
    _armed, timeout_ms, gap_ms, turns = zero.peek("__import__('moy_kernel').watchdog()")
    print("%s: %d turns watched, the longest gap %d ms of %d" % (
        zero.name, turns, gap_ms, timeout_ms))
    assert turns > 0, "the serving loop never fed the watchdog"
    assert gap_ms < timeout_ms
    r = Z.Repl(zero.b.ser)
    r.enter(clean=False)
    r.ser.write(STUCK_TURN.encode() + b"\x04")
    r.ser.flush()
    # the watchdog's panic, its record and the restart: the ROM's reset line
    # after the panic's "Rebooting", or the port gone with the reset
    said, end = bytearray(), time.monotonic() + timeout_ms / 1000 + 10
    r.ser.timeout = 0.2
    while time.monotonic() < end:
        at = said.find(b"Rebooting")
        if at >= 0 and b"rst:" in said[at:]:
            break
        try:
            said += r.ser.read(4096)
        except OSError:                 # pyserial's SerialException is one
            break
    # a reset through esptool attaches again and waits for the serving line
    zero.restart()
    rec = zero.peek("__import__('moy_crash').last()")
    print("%s: the crash record %r" % (zero.name, rec))
    assert rec is not None and rec["kind"] == "task_wdt", rec


@needs("headless")
def test_zy_the_suite_keeps_the_board_s_ram(zero):
    """The soak's question asked of the suite itself (owner, 2026-11-27,
    #351): the heaps `look` read after every test (nothing reset by the
    read), the suite's page left first. Between two resets the board serves
    what the tests ran -- pages loaded and signed in, carts synced, Get
    Carts, terminals, SSH sessions -- and keeps nothing of it: no module
    imported after the start (THE HEAP'S SHAPE, device/zero_host.py); on a
    board whose Python heap is one (the C3: those rules are its), that heap
    no more than SOAK_PY_KEPT under the stretch's first look and no more
    than SOAK_PY_TORN of it free outside its largest run; internal free and
    its largest block not falling past SOAK_FREE_BAND and SUITE_LARGEST_STEPS
    (Z.drift: the best of the stretch's last three looks against its second,
    so a test whose work is still being let go is not a leak, and a figure
    that keeps falling is; its first look follows the reset, a fresh boot's
    heap or one test's work after it), and the board answers after every
    look."""
    assert not zero.deaf, "the board answered nothing after the look that followed %s " \
        "(its host's loop taken up again, zero_host.pump)" % zero.deaf
    looks = [(t, n, k) for t, n, k in zero.trace if k is not None]
    assert looks and looks[0][0] == "the start", "no look at the start: %s" % [
        t for t, _n, _k in zero.trace]
    for t, n, k in looks:
        print("%s after %s (resets %d): python free %d, largest run %d; internal free %d, "
              "largest %d, low-water %d" % ((zero.name, t, n) + k["py"] + k["idf"]))
    stretches = {}
    for t, n, k in looks:
        stretches.setdefault(n, []).append((t, k))
    for n, run in sorted(stretches.items()):
        # A stretch's modules are its boot's: a reset into a store holding an
        # app with a service makes the services host's at that boot (THE
        # HEAP'S SHAPE), which the suite's start, with none, did not.
        first = run[0][1]
        for t, k in run:
            new = sorted(set(k["modules"]) - set(first["modules"]))
            assert not new, "after %s the board holds %s: a module made for good " \
                "mid-session" % (t, new)
            if not k["py_one"]:
                continue
            free, largest = k["py"]
            assert free - largest <= SOAK_PY_TORN, \
                "after %s the Python heap has %d bytes free, the largest run of them %d" % (
                    t, free, largest)
            assert first["py"][0] - free <= SOAK_PY_KEPT, \
                "after %s the Python heap is %d bytes shorter than after %s" % (
                    t, first["py"][0] - free, run[0][0])
        worked = run[1:]
        for i, what in ((0, "free"), (1, "largest block")):
            figures = [k["idf"][i] for _t, k in worked]
            if not figures:
                continue
            band = SOAK_FREE_BAND if i == 0 else _largest_band(figures[0])
            drop, past = Z.drift(figures, band)
            assert not past, "internal RAM's %s kept falling from %s on: %s" % (
                what, worked[0][0], [(t, k["idf"][i]) for t, k in worked])


@needs("headless")
def test_zy_the_kernel_region_and_the_runs_keep_nothing(zero):
    """THE GUARDS (native/moy_kernel/memory_lifetimes_2026-12.md) over the suite's heap
    trace, exact, no band: after every test the kernel's small-block pool
    has missed no block since the boot, the PSRAM ledger's kinds only a run
    holds (PROCS, ELF, LANES) hold nothing, and no block made after the
    start whose lifetime says it ends (RUN, BRIEF: THE MARK,
    native/moy_kernel/moy_kmem.h) is alive; the functions whose PSRAM census
    grew from a stretch's first look to its last are on the board's pinned
    residue (tests/glass/residue_pins.py): one not on it fails, a pinned one
    not found warns. The C3 keeps no pool, ledger, census or mark's table,
    and an image with none of them skips."""
    from glass import residue_pins
    import prof_sample
    # a look's KMEM: (pool, census, PSRAM total, the mark's table, the run
    # kinds); an image from before the mark printed no table
    looks = [(t, n, k["kmem"] if len(k["kmem"]) == 5 else k["kmem"][:3] + (None,) + k["kmem"][3:])
             for t, n, k in zero.trace if k is not None and k.get("kmem")]
    if not looks or all(km[0] is None and km[1] is None and km[3] is None
                        for _t, _n, km in looks):
        pytest.skip("the board keeps no small-block pool, no PSRAM census and no mark")
    pool = [(t, km[0], km[2]) for t, _n, km in looks if km[0] is not None]
    if pool:
        t, got, total = pool[-1]
        zero.conditions["kmem"] = {
            "kpool size": got[2] if len(got) > 2 else perf_pass.kpool_size(total),
            "kpool high": got[0], "kpool misses": got[1]}
        print("%s after %s: kpool %s" % (zero.name, t, zero.conditions["kmem"]))
    missed = [(t, km[0][1]) for t, _n, km in looks if km[0] is not None and km[0][1]]
    held = [(t, km[4]) for t, _n, km in looks if km[4] is not None and any(km[4])]
    late_ras = sorted({r[0] for _t, _n, km in looks if km[3] for r in km[3][1]})
    late_names, _why = prof_sample.site_names(str(zero.dir), late_ras)
    ended, made_late = [], set()
    for t, _n, km in looks:
        got = perf_pass.late(km, late_names)
        if got is not None:
            ended += [(t,) + r for r in perf_pass.ended_alive(got[1])]
            made_late.update(r[0] for r in got[1] if r[2] == "BOARD")
    zero.conditions["kmem late board"] = sorted(made_late)
    print("%s lasting blocks made after the mark: %s" % (zero.name, sorted(made_late)))
    assert not missed, "the kernel's pool refused blocks, after: %s" % missed
    assert not held, "PROCS, ELF, LANES held bytes with no run alive, after: %s" % held
    assert not ended, "RUN or BRIEF blocks alive between tests (after, function, bytes, " \
        "lifetime): %s" % ended
    stretches = {}
    for t, n, km in looks:
        if km[1] is not None:
            stretches.setdefault(n, []).append((t, km[1]))
    ras = sorted({r[0] for run in stretches.values() for _t, rows in run for r in rows})
    names, why = prof_sample.site_names(str(zero.dir), ras)
    found = set()
    for run in stretches.values():
        if len(run) > 1:
            found.update(perf_pass.residue(perf_pass.census(run[0][1], names),
                                           perf_pass.census(run[-1][1], names)))
    zero.conditions["residue"] = sorted(found)
    print("%s residue: %s" % (zero.name, sorted(found)))
    assert not missed, "the kernel's pool refused blocks, after: %s" % missed
    assert not held, "PROCS, ELF, LANES held bytes with no run alive, after: %s" % held
    if not stretches:
        return
    if why:
        pytest.skip("no symbols for this board's image: %s" % why)
    pinned = residue_pins.PINS.get(zero.name)
    if pinned is None:
        pytest.skip("no residue pin for %s yet; this suite's: %s" % (zero.name, sorted(found)))
    new, gone = perf_pass.residue_verdict(found, pinned)
    if gone:
        warnings.warn("%s: pinned residue sites this suite did not find (remove their "
                      "pins from tests/glass/residue_pins.py once fixed): %s" % (zero.name, gone))
    assert not new, "residue sites not pinned (a block a stretch made and kept): %s" % new


# -- given back -------------------------------------------------------------------------------


@needs("headless")
def test_zz_the_board_is_given_back(zero):
    """What the suite made goes, what it changed is written back, and the
    board serves where it served. A cart the suite left at a newer version
    of the same cart than at the start (same id, a higher manifest version:
    Get Carts installing the release's) stays as it is: the board pass may
    update each app (owner, 2026-12-06). Anything else the suite left
    behind fails here, an older version of a cart included."""
    with zero.repl() as r:
        left = _give_back(zero, r)
    zero.given_back = not left
    assert zero.url == zero.served_at, (zero.url, zero.served_at)
    assert not left, "the store differs from the suite's start: %s" % left


# -- the consoles' web console ---------------------------------------------------


@needs("console")
def test_the_web_console_add_on_fits_this_image(board):
    web_console_add_on_fits_the_image(board)


@needs("console", "http")
def test_the_board_serves_its_web_console(board):
    """`web` serves the browser console from this board over the network it
    joined: the page answers a GET from this machine, then the service goes
    off again as the console was found."""
    import urllib.request
    _needs_page(board)
    base = _served(board)
    try:
        with urllib.request.urlopen(base, timeout=20) as r:
            body = r.read(4096)
            assert r.status == 200, r.status
        assert b"<" in body, body[:80]
    finally:
        _web_off(board)


@contextlib.contextmanager
def _paged(board, base):
    """The page the console at `base` serves can come up: from its own copy,
    or for an online one with none from this machine's mirror."""
    state, online, want = board.pyval(
        "(__import__('moy_net').page_state(), __import__('moy_net').page_online(), "
        "__import__('moy_web').page_want())", strict=True)
    if state != 3 and online:                    # MOY_PAGE_READY
        with _mirrored(base, want):
            yield
        return
    yield


@pytest.fixture
def paged(board):
    """`_paged` for the test's length, once it has the console's address."""
    with contextlib.ExitStack() as held:
        yield lambda base: held.enter_context(_paged(board, base.rstrip("/")))


def _needs_page(board):
    """Skip a console whose page has nowhere to come from."""
    if board.pyval("__import__('moy_net').page_state() != 3 and "
                   "not __import__('moy_net').page_online()", strict=True):
        pytest.skip("no browser console add-on that fits this image on the board")


def _web_off(board):
    """The browser console off and its radio let go: the host keeps both for
    its goodbye (moy_net.h's MOY_WEB_CLOSING_MS, 5 s), so a page can say why.
    Stopped, never toggled: a toggle would start a host that died under the
    screen."""
    board.cmd("py ws.web.stop(); print('WEBOFF')", wait_for="WEBOFF", timeout=8.0)
    end = time.monotonic() + 12.0
    while ("web" in (board.state(keys=("wifi_held",)).get("wifi_held") or ())
           and time.monotonic() < end):
        board.drain(0.5)


def _skip_served_off(board, why):
    """Skip this test -- but not with the browser console left serving.

    `web` turns the browser console on (and shows its connection screen)
    before anyone knows whether the batch will land, and both of this
    test's early exits are taken after that. A bare skip ended the session
    with the console off its desk, and the suite shares ONE board in file
    order: every later test read a board not where it boots. The finally at
    the bottom does this for the paths that reach it."""
    _web_off(board)
    # A push that reached the board leaves its handler rescanning the store,
    # and on this board's TF card that is a minute during which nothing
    # answers. Skip only once the console is answering again, or the next
    # test reads a board that looks dead.
    board.cmd("state", wait_for="STATE ", timeout=120.0)
    pytest.skip(why)


def _web_up(board, face):
    """The browser console served, and its `url` or `paired_url`: asked for
    again where a join outlasted the time the console gives one
    (`on_glass.join_s`), skipped where none came."""
    line, most = None, on_glass.join_s(board) + 5.0
    for k in range(on_glass.JOIN_ASKS):
        if k:
            _web_off(board)
        line = board.cmd("web", wait_for="WEB ", timeout=60)
        t0 = time.monotonic()
        while time.monotonic() - t0 < most:
            url = board.pyval("ws.webhost.serving and ws.webhost.%s() or ''" % face,
                              timeout=20) or ""
            if ("#" if face == "paired_url" else "//") in url and "//0.0.0.0" not in url:
                print("WEB served %.1f s after ask %d" % (time.monotonic() - t0, k + 1))
                return url
            time.sleep(0.5)
    _skip_served_off(board, "the console did not serve on a network: %r" % line)


def _served(board):
    """The browser console served: its address; skipped where the bench has no
    network."""
    url = _web_up(board, "url")
    return url.split("#", 1)[0].rstrip("/")


# The bench's store on the internal flash of a console whose own is a card.
FLASH_STORE = "/zbench_web"
WEB_BENCH = """
import os as _zos
def _zw(path):
    def read():
        try:
            with open(path) as f:
                return f.read()
        except OSError:
            return None
    g = getattr(ws, 'with_sd', None)
    return read() if g is None else g(read)
_zwas = []
def _zroots(root):
    wh = ws.webhost
    _zwas.append((wh.carts_root, wh.files_root, wh.auth, wh._auth_source))
    wh.carts_root, wh.files_root, wh.auth = root + '/carts', root + '/files', root + '/system'
    wh._auth_source = lambda: root + '/system'
    wh._configure(wh.port)
def _zback():
    wh = ws.webhost
    if _zwas:
        wh.carts_root, wh.files_root, wh.auth, wh._auth_source = _zwas.pop()
        wh._configure(wh.port)
def _zmake(root):
    for d in ('', '/carts', '/files', '/system'):
        try:
            _zos.mkdir(root + d)
        except OSError:
            pass
def _zdrop(p):
    try:
        names = _zos.listdir(p)
    except OSError:
        try:
            _zos.remove(p)
        except OSError:
            pass
        return
    for n in names:
        _zdrop(p + '/' + n)
    _zos.rmdir(p)
"""


def _token(board):
    """The QR's token, minted now: base64url in the link, hex to a browser."""
    link = board.pyval("ws.webhost.paired_url()", timeout=60, strict=True)
    t = urllib.parse.parse_qs(link.split("#", 1)[1])["t"][0]
    return base64.urlsafe_b64decode(t + "=" * (-len(t) % 4)).hex()


def _bench_gone(board):
    """WEB_BENCH taken back: the console on its own store."""
    board.pyval(
        "(lambda g=ws._g: (g['_zback'](), g['_zdrop'](%r), [g.pop(k, None) for k in "
        "('_zw', '_zroots', '_zback', '_zwas', '_zmake', '_zdrop', "
        "'_zos')]) and None)()" % FLASH_STORE, timeout=60, strict=True)


def _unpair(board):
    """The browsers a check paired taken off, and no other: by the name a
    headless Chrome and the bench client give (board_pass.BROWSERS_OFF),
    never as what a list read before the check lacks."""
    import board_pass
    return board.pyval(board_pass.BROWSERS_OFF, timeout=60, strict=True)


def _room_to_pair(board):
    """Room for one browser more, what a killed check left behind taken off
    first. A console whose sixteen (MOY_WA_KEYS) are all its owner's lets none
    of them go for a check, and one whose keys file does not read says
    nothing about them: the check fails by that name, since a skip would show
    a pass as green whose page nobody looked at."""
    _unpair(board)
    keys = board.pyval("(ws.webhost.browsers(), __import__('moy_net').web_keys())[1]",
                       timeout=30, strict=True)
    if keys is None:
        pytest.fail("NOT RUN: the console's paired browsers do not read")
    if len(keys) >= 16:
        pytest.fail("NOT RUN: %d browsers of its owner's are paired, and one more takes the "
                    "oldest's place: its owner takes one off, in Settings" % len(keys))


@needs("console", "http")
def test_sync_push_writes_the_store_and_the_shelf_follows(board):
    """What a page saves is in this console's store: a batch posted to its own
    web address, sealed as a page's is, answers that every op landed, and the
    console reads each file back; a cart is on the live home at once. The
    browser that paired is in system/webkeys and signs in again once the
    console has read that file anew, as a restart does. On this console's own
    store and, where that is a card, on its internal flash too, whose writes
    the server's task makes itself (moy_kvfs.c, A WRITE NEEDS AN INTERNAL STACK). Every
    op is taken back the same way."""
    base = _served(board)
    try:
        board_page.http(base)("GET", "/sync")
    except OSError as exc:
        _skip_served_off(board, "board url unreachable from this machine: %s" % exc)

    def on(expr):
        return board.pyval("(lambda g=ws._g: %s)()" % expr, timeout=60, strict=True)

    def on_home():
        board.drain(0.5)
        return on("any((c.get('path') or '').endswith('pytest_sync.moy') "
                  "for c in ws.home.runnable_items())")

    def read(path):
        return on("g['_zw'](%r)" % path)

    main = "def _draw():\n    cls(11)\n"
    note = "Documents/zbench_web.md"
    words = "saved by a page %d\n" % int(time.time())

    def round_trip(carts, files, auth, token, home):
        sock = BoardPage(base, "zbench")
        page = sock.browser

        def push(root, *ops):
            status, doc = page.json("POST", "/sync", {
                "v": 1 if root == "carts" else 2, "root": root, "ops": list(ops)})
            assert (status, doc) == (200, {"ok": len(ops), "err": []}), (root, carts, doc)

        sock.signed(lambda b: b.pair_token(token))
        kid = page.keys[page.board][0]
        try:
            assert kid in (read(auth + "/webkeys") or ""), \
                "the paired browser is not kept in %s: gone at the next restart" % auth
            board.pyexec("import moy_net\nmoy_net.web_auth(None)\nmoy_net.web_auth(%r)" % auth,
                         strict=True)
            sock.signed(lambda b: b.sign_in())
            push("carts", {"p": "pytest_sync.moy/manifest.json",
                           "t": '{"title": "Pytest Sync", "type": "game", "main": "main.py"}'},
                 {"p": "pytest_sync.moy/main.py", "t": main})
            assert read(carts + "/pytest_sync.moy/main.py") == main
            assert not home or on_home() is True, "the shelf did not follow the page's batch"
            push("carts", {"p": "pytest_sync.moy", "dc": 1})
            assert read(carts + "/pytest_sync.moy/main.py") is None
            assert not home or on_home() is False
            assert read(files + "/" + note) is None, "a note of the bench's name is there"
            push("files", {"p": note, "t": words})
            assert read(files + "/" + note) == words
            assert page.json("GET", "/files.json")[1][note] == words
            push("files", {"p": note, "d": 1})
            assert read(files + "/" + note) is None
        finally:
            sock.drop()
            on("__import__('moy_net').web_key_drop(%r)" % kid)

    try:
        board.pyexec(WEB_BENCH, strict=True)
        _room_to_pair(board)
        own = on("(ws.webhost.carts_root, ws.webhost.files_root, ws.webhost.auth)")
        round_trip(*own, _token(board), home=True)
        if own[0].startswith("/sd"):
            on("g['_zmake'](%r)" % FLASH_STORE)
            on("g['_zroots'](%r)" % FLASH_STORE)
            round_trip(*(FLASH_STORE + d for d in ("/carts", "/files", "/system")),
                       _token(board), home=False)
    finally:
        _bench_gone(board)
        _web_off(board)


# A save's shapes: many small files in one batch (BATCH_BUDGET's 32 KB), and one
# big file in the parts a page sends it in, two a batch.
SAVE_FRAME_MS = 250                 # no frame of the glass beside a save is longer
AHEAD_S = 25                        # KV_AHEAD blocks erased, the saver's wait before them
SAVES = (
    ("32 KB in 8 files", [[{"p": "zsave.moy/f%d.lua" % i, "t": "-- save\n" * 512}
                           for i in range(8)]]),
    ("a 128 KB file", [[{"p": "zsave.moy/big.lua", "part": i + j, "t": "-- save\n" * 2048}
                        for j in range(2)] for i in range(0, 8, 2)]
     + [[{"p": "zsave.moy/big.lua", "pub": 1}]]),
)


@needs("console", "http")
def test_a_page_s_save_leaves_the_console_its_frames(board):
    """While a page saves into the console's internal flash, a game on its
    glass draws on: the longest frame of a save, and how many ran past 33 ms,
    beside those with none (the kernel's LOOP and HITCH lines, PERF DIAG on).
    Then the desk stands still a while, the blocks the save took are erased
    ahead (native/moy_store/moy_kvfs.c), and the same save again, beside the
    game again, finds all it takes (the first found none): some are left after it, and fewer of its
    frames are slow than of the first."""
    sock = BoardPage(_served(board), "zbench")
    was, page, longest, slow, spare = board.state()["diag"], sock.browser, {}, {}, {}

    def worst(name, secs, work=None):
        """The longest frame (ms) of the next `secs` and the frames past 33 ms,
        `work` on a thread beside them, and to its end."""
        t = threading.Thread(target=work or (lambda: None), daemon=True)
        board.drain(0.1)
        n0, end = len(board.lines), time.monotonic() + secs
        t.start()
        while (t.is_alive() or time.monotonic() < end) and time.monotonic() < end + 120:
            board.drain(0.2)
        assert not t.is_alive(), "the save did not end"
        board.wait_line("LOOP n=", 5.0)     # the period its last frames fell in
        said = "\n".join(board.lines[n0:])
        got = [int(v) for v in re.findall(r"LOOP n=.* max=(\d+)", said)]
        got += [int(v) for v in re.findall(r"HITCH ms=(\d+)", said)]
        assert got, "no LOOP line under PERF DIAG"
        longest[name] = max(got)
        slow[name] = sum(int(v) for v in re.findall(r"LOOP n=.* slow=(\d+)", said))

    def game():
        board.cmd("run coin quest", wait_for="REMOTE run")
        board.drain(6)                      # the launch's own frames

    def post(batches):
        out = []
        for ops in batches:
            got = page.json("POST", "/sync", {"v": 1, "root": "carts", "ops": ops})
            out.append(got == (200, {"ok": len(ops), "err": []}) or got)
        return out

    def saves(name, batches):
        took = []

        def save():
            t0 = time.monotonic()
            took.extend(post(batches))
            took.append(time.monotonic() - t0)

        worst(name, 12, save)
        assert took[:-1] == [True] * len(batches), took
        print("%s saved in %.1f s" % (name, took[-1]))

    def ready():
        return board.pyval("__import__('moy_store').kvol_ready()", strict=True)

    try:
        board.pyexec(WEB_BENCH, strict=True)
        board.pyval("(ws._g['_zmake'](%r), ws._g['_zroots'](%r)) and None"
                    % (FLASH_STORE, FLASH_STORE), timeout=60, strict=True)
        token = _token(board)
        sock.signed(lambda b: b.pair_token(token))
        board.cmd("diag 1", wait_for="REMOTE diag")
        game()
        worst("no save", 12)
        for name, batches in SAVES:
            for _ in range(8):              # what stands ready is spent, the game in front
                if not ready():
                    break
                post(SAVES[1][1])
            assert not ready(), "blocks still stand erased before the first save"
            saves(name, batches)
            board.leave_cart()
            board.drain(AHEAD_S)            # the desk, untouched
            left = ready()
            game()
            again = name + ", its blocks erased"
            saves(again, batches)
            spare[again] = ready()
            print("%d blocks stood erased before, %d after" % (left, spare[again]))
        print("the longest frame, ms: %s; frames past 33 ms: %s" % (longest, slow))
        assert max(longest.values()) <= SAVE_FRAME_MS, longest
        for name, _batches in SAVES:
            again = name + ", its blocks erased"
            assert spare[again] > 0, spare
            assert slow[again] < slow[name], slow
    finally:
        if sock.c is not None:
            sock.drop()
        if not was:
            board.cmd("diag 0", wait_for="REMOTE diag")
        board.leave_cart()
        _bench_gone(board)
        _web_off(board)


# THE TWO WRITERS (runtime/system/open_guard.py): a cart open on one side is
# read-only on the other. Carts every console seeds, the page's and the board's.
TWO_WRITERS = ("moybyte.star_catcher.moy", "moybyte.coin_quest.moy")
OPEN_MS = 5000                      # worker.js's: the page says its holds this often
CART_OF = ("[c for c in ws.home.runnable_items() "
           "if (c.get('path') or '').rstrip('/').endswith(%r)][0]")


@needs("console", "http")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_cart_open_on_one_side_is_read_only_on_the_other(board, paged, tmp_path):
    """The served page, paired by the QR's token in headless Chrome, opens
    one cart in its Editor: within OPEN_MS (and a round trip) the board's
    table holds it, and the board's Editor refuses it, "Open in a browser".
    The board's Editor then opens the other, and once the page has asked again
    (OPEN_MS) its Editor refuses that one, "Open on the console"."""
    _needs_page(board)
    _room_to_pair(board)
    page_cart, board_cart = TWO_WRITERS
    page, copy_asks = None, _copy_asks(board)

    def edits(cart, tag):
        """The page's Editor asked for `cart`: what it said, and when it was
        asked, by this machine's clock."""
        return _tagged(page.run([
            {"js": "window.__moyEdited = null, WORKER.postMessage({t: 'edit', cart: %s}), "
                   "window.__editAt = Date.now(), 1" % json.dumps(cart)},
            {"waitFor": "window.__moyEdited != null", "timeout": 30000},
            {"js": "window.__moyState().then(s => '%s ' + JSON.stringify({edited: "
                   "window.__moyEdited, at: window.__editAt, notice: s.notice_up}))" % tag}],
            quiet=True, strict=True), tag)

    try:
        page, load = _paired_page(board, paged, tmp_path)
        load("?dev=1&desktop=1", ())
        page.run([{"wait": OPEN_MS + 1000}], quiet=True)
        mine = edits(page_cart, "PAGE")
        assert mine["edited"].startswith("editing "), mine
        end = time.time() + 30
        while "carts/" + page_cart not in (
                board.pyval("__import__('moy_net').web_opens()", timeout=20) or ()):
            assert time.time() < end, "the board never held the page's cart"
            time.sleep(0.5)
        took = time.time() * 1000.0 - mine["at"]
        assert took < OPEN_MS + 3000, "the board held it %.0f ms after the page opened it" % took
        board.pyexec("ws.open_in_editor(%s)" % (CART_OF % page_cart))
        board.drain(0.5)
        refused = board.pyval("(ws.notice_up and ws.notice_up[0], "
                              "ws.spine.editor_holds())", timeout=20)
        assert refused == ("Open in a browser", False), refused
        board.pyexec("ws.open_in_editor(%s)" % (CART_OF % board_cart))
        board.drain(1.0)
        held = board.pyval("__import__('open_guard')._held['mine']", timeout=20)
        assert held == ("carts/" + board_cart,), held
        time.sleep(OPEN_MS / 1000.0 + 1)
        other = edits(board_cart, "BOARD")
        assert other["edited"] == "Open on the console", other
        assert other["notice"] and other["notice"][0] == "Open on the console", other
    finally:
        if page is not None:
            page.close()
        try:
            board.pyexec("ws.home.go_home()")
            board.drain(0.5)
            if board.state().get("desk") is False:
                board.pyexec("ws.home.open_desk()")
        finally:
            _web_off(board)
            _unpair(board)
            if copy_asks and not _copy_asks(board):
                _ask_again(board)
            board.cmd("state", wait_for="STATE ", timeout=120.0)    # _skip_served_off's


# The console's side of the Trash check: a bench file in a place that holds
# nothing on this board, so no row a key falls on is a person's, and a Trash of
# the check's own, the console's put aside for it (`_zaside`): a full one lets
# its oldest item go for each the check deletes.
CONSOLE_TRASH = """
import os as _zos, binascii as _zba
def _zst(fn):
    g = getattr(ws, 'with_sd', None)
    return fn() if g is None else g(fn)
def _zls(p):
    try:
        return _zos.listdir(p)
    except OSError:
        return None
def _zrm(p):
    for fn in (_zos.remove, _zos.rmdir):
        try:
            fn(p)
            return
        except OSError:
            pass
def _zsum(p):
    try:
        with open(p, 'rb') as f:
            return _zba.crc32(f.read())
    except OSError:
        return None
_zroot = __import__('moy_sync').files_root(ws.carts_root)
_ztrash = _zroot + '/.Trash'
def _zfree():
    for kind, d in (('downloads', 'Downloads'), ('roms', 'Roms')):
        if not _zls(_zroot + '/' + d):
            return kind, d, [_zroot + '/' + d] if _zls(_zroot + '/' + d) is None else []
def _zaside():
    if _zls(_ztrash + '_kept') is not None:
        raise OSError(_ztrash + '_kept: a run that died left the Trash there, to be put back')
    if _zls(_ztrash) is not None:
        _zos.rename(_ztrash, _ztrash + '_kept')
def _zunside():
    def drop(p):
        for n in _zls(p) or ():
            drop(p + '/' + n)
        _zrm(p)
    drop(_ztrash)
    if _zls(_ztrash + '_kept') is not None:
        _zos.rename(_ztrash + '_kept', _ztrash)
def _zmake(d, name, n):
    try:
        _zos.mkdir(_zroot + '/' + d)
    except OSError:
        pass
    with open(_zroot + '/' + d + '/' + name, 'wb') as f:
        f.write(b'the bench file of the one Trash\\n' * n)      # text: a page gets no binary
    return _zsum(_zroot + '/' + d + '/' + name)
def _zblock(kind):
    _zrm(_ztrash + '/' + kind)
    if _zls(_ztrash) is None:
        _zos.mkdir(_ztrash)             # an emptied Trash leaves no folder
    with open(_ztrash + '/' + kind, 'w') as f:
        f.write('')
def _zfiles(place, name):
    a = ws.app('files')
    if ws.wm.top_kind() != 'files':
        ws.spine.open_app(a)
    a.open_place(place)
    a.select(name)
    return a.sel_name()
def _zbox(key):
    r = ws.app('files').page_host().box(key)
    if r is None:
        return None
    w = getattr(ws.wm, 'windows', {}).get('files')
    ox, oy = w.content_rect()[:2] if w is not None and ws.wm.has_desk else (0, 0)
    k = getattr(ws, 'render_scale', 1)
    return ((r[0] + ox + r[2] // 2) * k, (r[1] + oy + r[3] // 2) * k)
"""


COPY_ASKED = ("window.__moyState().then(function (s) { "
              "var p = s.wifi_panel; return !!(p && p.card && p.card[0] == 'remove'); })")


NOT_NOW_S = 20.0


def _copy_asks(board):
    """Whether the console's page asks about its copy at its next load."""
    return board.pyval("ws.console_offline is not None and ws.console_offline.state()['asks']",
                       timeout=30, strict=True)


def _paired_page(board, paged, tmp_path):
    """The console's own page in headless Chrome, paired by its QR's token:
    (the browser, a function that loads the page again, with Files open unless
    given another query and steps). A console with a copy nobody chose has the
    page ask about it before anything opens: the answer is Not now, which the
    console keeps, so a test that found `_copy_asks` true ends with
    `_ask_again`."""
    url = _web_up(board, "paired_url")
    base, frag = url.split("#", 1)
    paged(base)
    page = Browser(types.SimpleNamespace(url=base.rstrip("/"), password=None), tmp_path / "chrome")
    frags = ["#" + frag]                    # spent by the first load
    not_now = [{"waitFor": COPY_ASKED, "timeout": 30000}, {"key": "Escape"},
               {"waitFor": "%s.then(function (up) { return !up; })" % COPY_ASKED,
                "timeout": 10000}]

    def load(query=FILES_DESK, then=OPEN_FILES):
        asks = _copy_asks(board)
        steps = [{"waitFor": "(function () { var s = document.getElementById('s'); "
                             "return !!(s && s.textContent == 'live'); })()", "timeout": 120000}]
        try:
            page.run(steps + (not_now if asks else []) + list(then),
                     query=query + (frags.pop() if frags else ""),
                     boot_ms=180000, strict=True, quiet=True)
        except AssertionError:
            # whether the console paired this browser, whatever the page heard
            print("PAIRED on the console: %s" % board.pyval(
                "[k[3] for k in ws.webhost.browsers() if k[3].startswith('Headless Chrome')]", timeout=60))
            raise
        t0 = time.monotonic()               # the page's answer is on its way
        while asks and _copy_asks(board):
            assert time.monotonic() - t0 < NOT_NOW_S, "Not now did not reach the console"
            time.sleep(0.2)
        if asks:
            print("NOT NOW told in %.1f s" % (time.monotonic() - t0))
    return page, load


def _ask_again(board):
    """The console's own Not now taken back: its owner has not answered."""
    board.pyexec("import os\nws.console_offline.op(lambda: os.remove(ws.console_offline._later_file))",
                 strict=True)
    assert _copy_asks(board)


def _served_link(board):
    """The browser console served, and (its address, its QR's fragment)."""
    url = _web_up(board, "paired_url")
    base, frag = url.split("#", 1)
    return base.rstrip("/"), "#" + frag


@needs("console", "http")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_works_offline_keeps_a_console_s_page_with_no_internet(board, tmp_path):
    """Works offline on a console whose page comes online: pressed in its own
    Settings it is chosen, where the store has the room, and refused with both
    sizes where it has not. Its copy on the board, a fresh browser that
    reaches the board and nothing else (`_offline_flags`) boots the console
    from it and pairs; pressed again the copy goes and the page is online.
    The release lists no copy for a worktree's image, so its build's goes in
    over the cable, as `tools/board.py BOARD addon` puts it."""
    import board_flash
    import push_cart

    def on(expr, timeout=60):
        return board.pyval(expr, timeout=timeout, strict=True)

    if not on("__import__('moy_net').page_online() and ws.console_offline is not None"):
        pytest.skip("this console's page is its own")
    st = on("ws.console_offline.state()")
    if st["on"] or on("ws.addon.copies()"):     # another image's too: the press takes every one
        pytest.skip("this console holds a copy: its owner's, left alone")
    if st["free"] - on("ws.console_offline.reserve") < st["needs"]:
        assert not on("ws.console_offline.choose(True)[0]")
        assert not on("ws.console_offline.chosen()"), "a choice with no room is kept"
        pytest.skip("%d KB free for a copy of %d: refused" % (st["free"] >> 10, st["needs"] >> 10))
    _room_to_pair(board)
    base, folder = None, None

    def idle():
        end = time.monotonic() + 120
        while on("ws.console_offline.state()['busy']") and time.monotonic() < end:
            board.drain(1.0)
        got = on("ws.console_offline.state()")
        assert not got["busy"], got
        return got

    def boots(out, flags):
        """The page in a browser of its own: where its console came from."""
        base, frag = _served_link(board)
        page = Browser(types.SimpleNamespace(url=base, password=None), out, flags)
        try:
            text = page.run([{"waitFor": "(function () { var s = document.getElementById('s'); "
                                         "return !!(s && s.textContent == 'live'); })()",
                              "timeout": 120000},
                             {"waitFor": BOOTED, "timeout": 120000},
                             {"js": "'BOOT ' + JSON.stringify(window.moyBoot || null)"}],
                            query="?handheld=1&dev=1" + frag, boot_ms=180000, strict=True, quiet=True)
        finally:
            page.close()
            _unpair(board)
        return _tagged(text, "BOOT")["from"]

    before = on("__import__('moy_code').stats()['area']")
    try:
        on("ws.console_offline.press() or 1")
        print("chosen: %s" % idle())
        assert on("ws.console_offline.chosen()")
        local = board_flash.addon_folder(str(glass.BOARD_DIR), str(tmp_path))
        folder = os.path.basename(local)
        push_cart.push_folder(board, glass.BOARD_DIR, local, folder)
        got = on("(ws.addon.point(again=True), ws.console_offline.state())[1]")
        assert got["installed"] and got["on"], got
        base = _served_link(board)[0]
        assert json.loads(_get(base + "/sync")[0])["local"] == 1
        flags = _offline_flags(types.SimpleNamespace(url=base))
        assert boots(tmp_path / "offline", flags) == "board"
        on("ws.console_offline.press() or 1")
        got = idle()
        assert not got["on"] and not got["installed"], got
        assert folder not in on("__import__('os').listdir(ws.carts_root)")
        assert json.loads(_get(base + "/sync")[0])["local"] == 0
        folder = None
    finally:
        on("ws.console_offline.chosen() and ws.console_offline.choose(False) and 1")
        if folder is not None:
            push_cart.drop_folders(board, [folder])
        if base is not None:
            _web_off(board)
        _home_desk(board)
        print("the code area: %s, then %s" % (before, on("__import__('moy_code').stats()['area']")))
        board.cmd("state", wait_for="STATE ", timeout=120.0)


@needs("console", "http")
@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_page_and_the_console_share_one_trash(board, paged, tmp_path):
    """A file deleted in the served page's Files is in this console's Trash,
    where its own Files restores it; deleted in its own Files, the page
    restores it, byte for byte each time. Where the Trash cannot take it, the
    console asks "Delete for good?" on its screen: a tap on Cancel keeps it,
    one on Delete removes it."""
    _needs_page(board)
    board.pyexec(CONSOLE_TRASH, strict=True)

    def on(expr):
        return board.pyval("ws._g['_zst'](lambda g=ws._g: %s)" % expr, timeout=30, strict=True)

    free = on("g['_zfree']()")
    if free is None:
        pytest.skip("Roms and Downloads both hold files here: no place of the check's own")
    kind, folder, made = free
    name = "zbench.txt"
    here, there = "g['_zroot'] + '/%s/%s'" % (folder, name), "g['_ztrash'] + '/%s/%s'" % (kind, name)

    def where():
        return on("(g['_zsum'](%s), g['_zsum'](%s))" % (here, there))

    def act(place, verb):
        assert board.pyval("ws._g['_zfiles'](%r, %r)" % (place, name), strict=True) == name
        board.pyexec("ws.app('files')._act(%r, %r)" % (verb, name), strict=True)
        board.drain(1.0)

    def tap(key):
        at = board.pyval("ws._g['_zbox'](%r)" % key, strict=True)
        assert at, "%s is not on the glass" % key
        board.tap(at[0], at[1], settle=1.0)

    _room_to_pair(board)
    on("g['_zaside']()")
    copy_asks = _copy_asks(board)
    page = None
    try:
        crc = on("g['_zmake'](%r, %r, 160)" % (folder, name))
        page, load = _paired_page(board, paged, tmp_path)
        load()
        _in_files(page, kind, "Delete")
        page.run(FILES_SENT, quiet=True)
        assert where() == (None, crc), "deleted on the page"
        act("trash", "RESTORE")
        assert where() == (crc, None), "restored on the console"
        act(kind, "DEL")
        assert where() == (None, crc), "deleted on the console"
        first = board.pyval("ws.app('files').trash[0]", strict=True)
        assert tuple(first) == (kind, name), "the Trash's first row is not the check's: %r" % (first,)
        load()
        _in_files(page, "trash", "v_restore")
        page.run(FILES_SENT, quiet=True)
        assert where() == (crc, None), "restored on the page"
        page.close()
        _web_off(board)

        on("g['_zblock'](%r)" % kind)
        act(kind, "DEL")
        asked = "[ws.app('files').dialog, ws.app('files').engine.focus_key, ws.app('files').status]"
        assert board.pyval(asked, strict=True)[:2] == ["final", "Cancel"]
        tap("Cancel")
        assert board.pyval("ws.app('files').dialog") is None and where()[0] == crc, "Cancel"
        act(kind, "DEL")
        tap("Delete")
        assert where() == (None, None), "Delete"
        assert board.pyval(asked, strict=True)[::2] == [None, "Deleted"]
    finally:
        if page is not None:
            page.close()
            _web_off(board)
        _unpair(board)
        if copy_asks and not _copy_asks(board):
            _ask_again(board)
        on("g['_zrm'](%s)" % here)
        on("g['_zunside']()")
        for p in reversed(made):
            on("g['_zrm'](%r)" % p)
        board.pyexec("for _k in [k for k in ws._g if k[:2] == '_z']:\n    del ws._g[_k]")
        _home_desk(board)
        board.cmd("state", wait_for="STATE ", timeout=120.0)
