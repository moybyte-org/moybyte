"""THE HEAP'S SHAPE (device/zero_host.py), held on a host (#319).

A C3 has one Python heap of 66 KB and its store host keeps two thirds of it
for good. What a request works in is the rest, and it stays one run only
while three rules hold: what lives for good is made at start, the heap
collects every GC_STEP bytes, and a request leaves what it found. Each was
broken once without a test failing, and the board then refused an install or
an upload some minutes into a session, on whichever request met the hole.

The twin (tests/zero_twin.py) is the board's own start and loop under the
board model's MicroPython, over the kernel's webhost on a real socket, with
the free heap a C3 has after its start. A page's session is played at it
round after round (sign in, pull, a cart saved with its cover, Settings, Get
Carts' list, an install and its removal, the Wi-Fi panel's scan, an update
check, a backup), and after each round the heap must be what it was after the first.
"""
import base64
import http.server
import io
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "device"))
sys.path.insert(0, str(ROOT))

import seal_client                                      # noqa: E402
from test_install_heap import _repo                     # noqa: E402
from test_ota_signing import TEST_KEYS                  # noqa: E402

import zero_glass                                       # noqa: E402
import zero_host                                        # noqa: E402
from net_ports import free_port                         # noqa: E402
from tools import board_config                          # noqa: E402

# What a C3's Python heap has free once its host is up, at the least
# (tests/glass/test_web.py holds the board to it).
C3_FREE = zero_glass.IDLE_PY_FREE
# (what the twin's start keeps, what the C3 had free idle), of one tree: the
# board's line is test_get_carts_installs_and_reinstalls_on_the_board's `idle:`.
# The twin counts more than the board keeps (a compiled module's table of
# constants, which an image has in flash), so it errs to the strict side.
AT_ONCE = (57995, 24288)
# What a session may leave behind. KEPT: the bytes the host holds over what
# it held at its start (the last request's state: a folder's name, a verdict).
# TORN: the free bytes outside the largest free run, which is where those
# few objects lie: no further above what is live than the collect's step
# and the request's own work let them be made.
KEPT = 1536
TORN = 2 * zero_host.GC_STEP
ROUNDS = 6
HANG_S = 180                        # an answer later than this is a hang, on any machine
BLOCK = 16                          # a 32-bit heap's block
PASSWORD = "twin-bench-1"


# -- rule 1: what a running host can import is in LASTING ---------------------

# The staged modules a running host never imports, and why.
NEVER_AT_RUN = {
    "boot": "the image's entry",
    "main": "the image's entry",
    "zero_host": "the host itself",
    "zero_setup": "the setup form: start's, on a board with no network, and dropped once it ends",
    "page_backup": "a page's backup, loaded for it and let go after it: zero_host.Backup",
    "backup_out": "the same",
    "moy_backup": "the same, and a store format step inside start",
    "rsa_check": "the signature check of a host without the kernel's (a page)",
}


def _imports(path):
    """(at import, inside a function) of one module: the base names."""
    import ast
    top, late = set(), set()

    def walk(node, deep):
        for n in ast.iter_child_nodes(node):
            inner = deep or isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
            names = ()
            if isinstance(n, ast.Import):
                names = [a.name for a in n.names]
            elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
                names = [n.module]
            elif (isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                  and n.func.id == "__import__" and n.args
                  and isinstance(n.args[0], ast.Constant)):
                names = [str(n.args[0].value)]
            (late if deep else top).update(x.split(".")[0] for x in names)
            walk(n, inner)

    walk(ast.parse(path.read_text()), False)
    return top, late


def _source(name):
    for d in ("device", "runtime"):
        got = sorted((ROOT / d).rglob(name))
        if got:
            return got[0]
    return None


@pytest.mark.parametrize("board", ["esp32c3_zero", "seeed_xiao_esp32s3_zero"])
def test_every_module_a_running_zero_can_import_is_made_at_its_start(board):
    """A module first imported by a request is a few KB made for good in the
    middle of that request's work. So every module the image stages is one
    of: in LASTING, imported by a LASTING module as it loads, or named in
    NEVER_AT_RUN with the reason no request reaches it."""
    staged = board_config.staged_modules(ROOT / "firmware" / board, ROOT)
    tops = {}
    for name in staged:
        src = _source(name)
        assert src is not None, name
        tops[name[:-3]] = _imports(src)[0]
    made = set()
    todo = [m for m in zero_host.LASTING if m in tops]
    while todo:
        m = todo.pop()
        if m not in made:
            made.add(m)
            todo.extend(d for d in tops[m] if d in tops)
    late = sorted(m for m in tops if m not in made and m not in NEVER_AT_RUN)
    assert late == [], (
        "%s stages %s, which nothing imports at the host's start: add it to "
        "zero_host.LASTING, or to NEVER_AT_RUN with why no request imports it"
        % (board, late))


# The modules a staged module imports inside a function that no Zero has:
# the import fails there, or its line is never reached.
NOT_ON_A_ZERO = {
    "runtime": "the host's package",
    "backup_job": "a console's restore (moy_seed.restore_left): a Zero has no screen to ask on",
    "blocks": "the block compiler: a console's editor",
    "cover_png": "a console's cover reader",
    "shell_servers": "a console's servers",
    "traceback": "the host's",
    "ubinascii": "the name an older MicroPython gave binascii",
    "wallclock": "a console's clock",
    "carts_data": "the image's roster, read by the seed inside start",
    "zero_svc": "the apps' services; zero_host.make_services imports it at the "
                "start, where an installed app declares a service",
    "zero_offline": "Works offline, staged where the image has an updater (the XIAO)",
    "card_store": "a console's card: moy_ota asks it only where the board has an installer "
                  "(OtaUpdater.installer(), #385), which no Zero has",
    "backup_job": "a console's restore: moy_seed asks it only of a store with a restore's own "
                  "folder in it, and a Zero takes none back (runtime/carts/moy_seed.py)",
}


@pytest.mark.parametrize("board", ["esp32c3_zero", "seeed_xiao_esp32s3_zero"])
def test_every_built_in_a_request_can_import_is_imported_at_the_start(board):
    """A built-in's first import grows sys.modules where the heap then
    stands: each one a staged module imports inside a function, or as it loads
    where a request loads it (zero_host.Backup.MODULES), is in BUILT_IN, or in
    NOT_ON_A_ZERO with why."""
    staged = board_config.staged_modules(ROOT / "firmware" / board, ROOT)
    mods = {n[:-3] for n in staged}
    late = set()
    for name in staged:
        late |= _imports(_source(name))[1]
    for name in zero_host.Backup.MODULES:
        late |= _imports(_source(name + ".py"))[0]
    unknown = sorted(late - mods - set(zero_host.BUILT_IN) - set(NOT_ON_A_ZERO))
    assert unknown == [], (
        "%s: %s imported inside a function of a staged module: add it to "
        "zero_host.BUILT_IN, or to NOT_ON_A_ZERO with why" % (board, unknown))


def test_lasting_names_only_modules_a_zero_stages():
    staged = set()
    for board in ("esp32c3_zero", "seeed_xiao_esp32s3_zero"):
        staged |= {n[:-3] for n in board_config.staged_modules(ROOT / "firmware" / board, ROOT)}
    assert sorted(m for m in zero_host.LASTING if m not in staged) == []


# -- the twin ----------------------------------------------------------------


class _Shelf(http.server.BaseHTTPRequestHandler):
    """An index and its release assets over HTTP, by range as a board asks."""
    routes = {}
    protocol_version = "HTTP/1.1"

    def do_GET(self):                                   # noqa: N802
        data = self.routes.get(self.path)
        if data is None:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        span = re.match(r"bytes=(\d+)-(\d+)", self.headers.get("Range") or "")
        if span:
            a, b = int(span.group(1)), int(span.group(2))
            part = data[a:b + 1]
            self.send_response(206)
            self.send_header("Content-Range", "bytes %d-%d/%d" % (a, a + len(part) - 1, len(data)))
        else:
            part = data
            self.send_response(200)
        self.send_header("Content-Length", str(len(part)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(part)
        self.close_connection = True

    def log_message(self, *a):
        pass


class Twin:
    def __init__(self, tmp_path, step=None, free=C3_FREE):
        from unix_mp import require_unix_mp
        exe = require_unix_mp(board_model=True, why="a board's heap is the boards' model's")
        self.web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Shelf)
        base = "http://127.0.0.1:%d" % self.web.server_address[1]
        repo = _repo(base + "/shelf")
        _Shelf.routes = dict((u[len(base):], d) for u, d in repo.routes().items())
        threading.Thread(target=self.web.serve_forever, daemon=True).start()
        self.shelf = repo.url("index.json")
        self.port = free_port()
        conf = tmp_path / "twin.json"
        conf.write_text(json.dumps({
            "port": self.port, "keys": TEST_KEYS, "free": free, "step": step,
            "password": PASSWORD, "shelf": self.shelf,
            "manifest": base + "/release/ota.json"}))
        self.store = tmp_path / "moy"
        self.logpath = tmp_path / "twin.log"
        self.logf = open(self.logpath, "w")
        self.proc = subprocess.Popen(
            [exe, "-X", "heapsize=1M", str(ROOT / "tests" / "zero_twin.py"), _rom(), str(conf)],
            cwd=str(tmp_path), stdin=subprocess.PIPE, stdout=self.logf,
            stderr=subprocess.STDOUT)
        self.wait("READY")

    def log(self):
        return self.logpath.read_text(errors="replace")

    def wait(self, line):
        end = time.monotonic() + HANG_S
        while True:
            text = self.log()
            if any(ln.strip() == line for ln in text.splitlines()):
                return text
            assert self.proc.poll() is None and time.monotonic() < end, text[-3000:]
            time.sleep(0.02)

    def send(self, method, target, body=b""):
        with socket.create_connection(("127.0.0.1", self.port), timeout=HANG_S) as c:
            c.sendall(("%s %s HTTP/1.1\r\nHost: x\r\nContent-Length: %d\r\n\r\n"
                       % (method, target, len(body))).encode() + body)
            data = b""
            while True:
                k = c.recv(65536)
                if not k:
                    return data
                data += k

    def heap(self, tag):
        """(free, held, largest free run, modules imported since start)."""
        self.proc.stdin.write(tag.encode() + b"\n")
        self.proc.stdin.flush()
        text = self.wait("END " + tag)
        said = text[text.rindex("HEAP " + tag):]
        _h, _t, free, used, *mods = said.splitlines()[0].split()
        run = int(re.search(r"max free sz: (\d+)", said).group(1)) * BLOCK
        return int(free), int(used), run, [m for m in mods if m != "-"]

    def kept(self):
        """The bytes the start keeps, less the names a board has in flash."""
        text = self.log()
        names = [int(n) for n in re.findall(r"n_total_bytes=(\d+)", text)]
        return int(re.search(r"^KEPT (\d+)", text, re.M).group(1)) - (names[1] - names[0])

    def end(self):
        self.proc.kill()
        self.proc.wait()
        self.logf.close()
        self.web.shutdown()
        self.web.server_close()


_ROM = []


def _rom():
    """The file of a ROM file system holding every module the C3's image
    stages, compiled; made once per process."""
    if not _ROM:
        import atexit
        import importlib.util
        import shutil
        import tempfile
        from unix_mp import BOARD_MODEL
        tree = Path(BOARD_MODEL).resolve().parents[3]
        cross = tree / "mpy-cross" / "build" / "mpy-cross"
        assert cross.exists(), "no mpy-cross: make unix-micropython"
        spec = importlib.util.spec_from_file_location(
            "romfs", tree / "tools" / "mpremote" / "mpremote" / "romfs.py")
        romfs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(romfs)
        work = Path(tempfile.mkdtemp(prefix="moy_zero_rom_"))
        atexit.register(shutil.rmtree, work, True)
        w = romfs.VfsRomWriter()
        staged = board_config.staged_modules(ROOT / "firmware" / "esp32c3_zero", ROOT)
        for name, path in sorted(staged.items()):
            out = work / (name[:-3] + ".mpy")
            subprocess.run([str(cross), "-s", name, "-o", str(out), str(path)], check=True)
            w.mkfile(out.name, out.read_bytes())
        (work / "rom").write_bytes(w.finalise())
        _ROM.append(work / "rom")
    return str(_ROM[0])


def _until(page, path, done):
    end = time.monotonic() + HANG_S
    while True:
        st, doc = page.json("GET", path)
        assert st == 200, doc
        if done(doc):
            return doc
        assert time.monotonic() < end, doc
        time.sleep(0.02)


def _ask(page, path, body):
    st, doc = page.json("POST", path, body)
    assert st == 200 and doc.get("ok") is not False, (st, doc.get("message"), doc.get("state"), doc.get("error"))
    return doc


def _sync(page, ops, root=None):
    doc = {"v": 1, "ops": ops} if root is None else {"v": 2, "root": root, "ops": ops}
    st, got = page.json("POST", "/sync", doc)
    assert st == 200 and got == {"ok": len(ops), "err": []}, got


def _round(page, twin, k):
    """One visit of a page, as its worker makes one."""
    page.sign_in()
    assert page.call("GET", "/carts.json")[0] == 200
    st, console = page.json("GET", "/console.json")
    assert st == 200
    # a cart made on the page: its text, then its cover in two parts
    cover = os.urandom(20000)
    b64 = [base64.b64encode(cover[i:i + 12000]).decode() for i in (0, 12000)]
    _sync(page, [{"p": "twin.moy/manifest.json",
                  "t": json.dumps({"format": "moy-1", "title": "Twin %d" % k,
                                   "runtime": "python", "main": "main.py"})},
                 {"p": "twin.moy/main.py", "t": "# a line of a cart\n" * 600}])
    _sync(page, [{"p": "twin.moy/cover.png", "b": b64[0], "part": 0}])
    _sync(page, [{"p": "twin.moy/cover.png", "b": b64[1], "part": 1},
                 {"p": "twin.moy/cover.png", "pub": 1}])
    assert (twin.store / "carts" / "twin.moy" / "cover.png").read_bytes() == cover
    # Settings
    _sync(page, [{"p": "system/settings", "t": console["system/settings"]}], root="system")
    # Get Carts: the shelves (the page reads each shelf's index itself), an
    # install and its removal
    _ask(page, "/official", {"action": "check"})
    assert twin.shelf in _until(page, "/official", lambda d: "shelves" in d)["shelves"]
    _ask(page, "/official", {"action": "install", "folder": "target.moy", "index": twin.shelf})
    got = _until(page, "/official", lambda d: d["state"] in ("idle", "done", "asking") or d["error"])
    if got["state"] == "asking":
        _ask(page, "/official", {"action": "agree", "password": PASSWORD})
        got = _until(page, "/official", lambda d: d["state"] in ("idle", "done") or d["error"])
    assert not got["error"], got
    assert (twin.store / "carts" / "target.moy" / "level.bin").stat().st_size == 40000
    _ask(page, "/official", {"action": "remove", "folder": "target.moy"})
    assert not _until(page, "/official", lambda d: d["state"] in ("idle", "done") or d["error"])["error"]
    assert not (twin.store / "carts" / "target.moy").exists()
    # the Wi-Fi panel's scan
    _ask(page, "/wifi", {"action": "scan"})
    time.sleep(0.4)
    wifi = _until(page, "/wifi", lambda d: not d["scanning"])
    assert len(wifi["nets"]) == 12 and wifi["signal"] is None
    # an update check
    _ask(page, "/update", {"action": "check"})
    _until(page, "/update", lambda d: d.get("state") not in ("checking", "queued"))
    # a backup kept by the page
    job = _ask(page, "/backup", {"action": "look"})["job"]
    d = _until(page, "/backup", lambda d: d["state"] != "looking")
    assert d["state"] == "ready", d
    assert _ask(page, "/backup", {"action": "write", "job": job, "files": True})["state"] == "copying"
    got = b""
    while True:
        st, b = page.call("GET", "/backup?job=%d&at=%d" % (job, len(got)))
        assert st == 200, (b, [ln for ln in twin.log().splitlines() if "MemoryError" in ln][-2:])
        got += b
        if not b and page.json("GET", "/backup?job=%d" % job)[1].get("size") == len(got):
            break
    with zipfile.ZipFile(io.BytesIO(got)) as z:
        assert z.testzip() is None and "moybyte/carts/twin.moy/cover.png" in z.namelist()
        assert not any(PASSWORD.encode() in z.read(n) for n in z.namelist())
    _ask(page, "/backup", {"action": "stop", "job": job})
    # the cart removed on the page
    _sync(page, [{"p": "twin.moy", "dc": 1}])


def _session(tmp_path, rounds, **kw):
    """[(free, held, run, modules)] after each round of one twin's session."""
    twin = Twin(tmp_path, **kw)
    try:
        page = seal_client.Browser(twin.send)
        page.pair_password(PASSWORD)
        out = [twin.heap("start")]
        # The twin starts in a heap far larger than a board's, so that its
        # start ends as a board's does: with what is free in one run. A twin that starts torn is not the board.
        assert out[0][0] - out[0][2] <= 1024, "the twin's own start left %d free in a run of %d" % (
            out[0][0], out[0][2])
        for k in range(rounds):
            _round(page, twin, k)
            out.append(twin.heap("round%d" % k))
        assert "MemoryError" not in twin.log(), twin.log()[-3000:]
        return out
    finally:
        twin.end()


def _verdict(rows):
    """Why the session's heap is not the start's, or None."""
    free0, held0, run0, _m = rows[0]
    for k, (free, held, run, mods) in enumerate(rows[1:], 1):
        if mods:
            return "round %d imported %s: a module made for good mid-session" % (k, mods)
        if held > held0 + KEPT:
            return "round %d holds %d bytes more than the start did" % (k, held - held0)
        if free - run > (free0 - run0) + TORN:
            return "round %d: %d bytes free, the largest run of them %d" % (k, free, run)
    return None


def _table(rows):
    return "\n".join("free %6d  held %+6d  run %6d  %s"
                     % (r[0], r[1] - rows[0][1], r[2], " ".join(r[3])) for r in rows)


def test_a_session_leaves_the_heap_as_the_start_left_it(tmp_path):
    rows = _session(tmp_path, ROUNDS)
    print("\n" + _table(rows))
    assert _verdict(rows) is None, _table(rows)


def _games(twin, files):
    for i in range(files):
        d = twin.store / "carts" / ("me.game%02d.moy" % (i // 5))
        d.mkdir(parents=True, exist_ok=True)
        (d / ("part%d.lua" % (i % 5))).write_bytes(os.urandom(300))


def test_a_store_of_many_files_is_kept_whole_or_said_to_be_too_many(tmp_path):
    """The names of a store's files are the one thing a backup keeps in the
    heap by their number. What the page is told comes from its first look,
    never from an archive that stops halfway, and the board serves on."""
    twin = Twin(tmp_path)
    try:
        page = seal_client.Browser(twin.send)
        page.pair_password(PASSWORD)
        page.sign_in()
        _games(twin, 120)
        job = _ask(page, "/backup", {"action": "look"})["job"]
        d = _until(page, "/backup", lambda d: d["state"] != "looking")
        assert (d["state"], d["games"]) == ("ready", 24), twin.log()[-2000:]
        _ask(page, "/backup", {"action": "write", "job": job, "files": True})
        got = b""
        while page.json("GET", "/backup?job=%d" % job)[1].get("size") != len(got):
            st, b = page.call("GET", "/backup?job=%d&at=%d" % (job, len(got)))
            assert st == 200, twin.log()[-2000:]
            got += b
        with zipfile.ZipFile(io.BytesIO(got)) as z:
            assert z.testzip() is None
            assert sum("/me.game" in n for n in z.namelist()) == 120
        _ask(page, "/backup", {"action": "stop", "job": job})

        _games(twin, 600)
        _ask(page, "/backup", {"action": "look"})
        d = _until(page, "/backup", lambda d: d["state"] != "looking")
        assert (d["state"], d["error"]) == ("error", "memory")
        assert page.json("GET", "/wifi")[0] == 200
    finally:
        twin.end()


def test_what_the_start_keeps_leaves_the_room_the_twin_plays_in(tmp_path):
    """What a session is played in above is what the C3 has left only while
    the host keeps no more than it did (the twin fills the rest of its heap
    itself): a module, a function or a table more in any module the image
    stages comes off it. The twin's start says what it keeps, and the
    board's free heap is judged from the last pair of readings (AT_ONCE)."""
    twin = Twin(tmp_path)
    try:
        kept = twin.kept()
    finally:
        twin.end()
    was, board = AT_ONCE
    free = board - (kept - was)
    print("\nthe start keeps %d bytes (%+d): about %d free on a C3" % (kept, kept - was, free))
    assert free >= C3_FREE, (
        "the start keeps %d bytes more than when a C3 had %d free: about %d now, under the %d "
        "an install is played in. Load a module where it is used, share a table's rows, or drop "
        "what no Zero reaches; then read both again (AT_ONCE)" % (kept - was, board, free, C3_FREE))


def test_the_start_cuts_the_landing_once_everything_it_keeps_is_made(tmp_path):
    """Rule 4: the landing is cut once, after the SSH server and the apps'
    services are made and before the serving line, so no block the start
    keeps is made in it."""
    twin = Twin(tmp_path)
    try:
        lines = [ln.strip() for ln in twin.log().splitlines()]
    finally:
        twin.end()
    cut = [i for i, ln in enumerate(lines) if ln == "LANDING cut"]
    serving = [i for i, ln in enumerate(lines) if ln.startswith("ZERO serving")]
    assert len(cut) == 1 and serving and cut[0] < serving[0], "\n".join(lines[-40:])


def test_a_heap_left_to_fill_before_it_collects_fails_the_same_session(tmp_path):
    """Rule 2 taken away (no step: the collect runs when the heap is full),
    the same session ends as the board's did: a request refused for want of
    memory with most of the heap free, or the free run torn. The twin sees
    the failure it is there for."""
    try:
        rows = _session(tmp_path, 3, step=-1)
    except AssertionError as refused:
        assert "emory" in str(refused), refused
        return
    assert "largest run" in (_verdict(rows) or ""), _table(rows)
