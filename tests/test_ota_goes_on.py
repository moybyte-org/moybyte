"""A download over a connection that breaks (native/moy_net/moy_ota.h, GOING
ON): opened again from its next byte into the same sink and the same running
sha256. The server here is a script: what each connection answers, how many
bytes it sends and how it ends (closed, reset, or left hanging). The clock is
the net layer's, moved on by the test, so no wait is a real one."""

import ctypes
import hashlib
import random
import socket
import struct
import sys
import threading
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]

from runtime.toolkit import layout_base as _layout_base  # noqa: E402,F401
import test_settings_layer_pixels as shots  # noqa: E402
import update_ui  # noqa: E402
from runtime import net_binding as nb  # noqa: E402
from ui_said import said  # noqa: E402
from update_screen import button, draw  # noqa: E402

SPEAKS = "moyinst1 card net hosted=3.1.0"
SINKS = ("slot", "file", "installer", "c6")
TOO_WEAK = "The connection is too weak. Try again later."
CHANGED = "The update changed. Check again."


def image(n=30000):
    """An image every sink takes: an ESP image's first byte, the installer's
    app description, then bytes no two pages of which are alike."""
    head = bytearray(0x70)
    head[0] = 0xE9
    head[0x20:0x24] = (0xABCD5432).to_bytes(4, "little")
    head[0x30:0x30 + len(SPEAKS)] = SPEAKS.encode()
    head[0x50:0x50 + 13] = b"moy_installer"
    return bytes(head) + random.Random(7).randbytes(n - len(head))


class Script:
    """Each connection takes the next of `says`, the last one again and again:
    a function of (this, the connection, the byte its Range asks from)."""

    def __init__(self, blob, *says):
        self.blob, self.says = blob, list(says)
        self.starts = []                # the first byte each request asked for
        self.held = []
        self.s = socket.create_server(("127.0.0.1", 0))
        self.url = "http://127.0.0.1:%d/new.bin" % self.s.getsockname()[1]
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            data = b""
            while b"\r\n\r\n" not in data:
                k = c.recv(4096)
                if not k:
                    break
                data += k
            at = 0
            for line in data.decode().split("\r\n"):
                if line.lower().startswith("range: bytes="):
                    at = int(line[13:].rstrip("-"))
            self.starts.append(at)
            say = self.says.pop(0) if len(self.says) > 1 else self.says[0]
            try:
                say(self, c, at)
            except OSError:
                pass

    def end(self):
        self.s.close()
        for c in self.held:
            c.close()


def part(send=None, end="close", ranges=True, etag=None, total=None, status=None, off=0,
         blob=None):
    """One answer: `send` bytes of the body (None: all), then the end."""
    def say(srv, c, at):
        body = srv.blob if blob is None else blob
        n = len(body) if total is None else total
        head = ""
        if status:
            line, body, size = "%d No" % status, b"", 0
        elif at and ranges:
            line, size = "206 Partial Content", n - at
            head = "Content-Range: bytes %d-%d/%d\r\n" % (at + off, n - 1, n)
            body = body[at:]
        else:
            line, size = "200 OK", n
        if etag:
            head += "ETag: %s\r\n" % etag
        c.sendall(("HTTP/1.1 %s\r\nContent-Length: %d\r\n%s\r\n" % (line, size, head)).encode()
                  + body[:send])
        if end == "hang":
            srv.held.append(c)
            return
        if end == "reset":
            c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        c.close()
    return say


def _held():
    return ctypes.c_uint64.in_dll(nb._lib(), "moy_net_host_out").value


@pytest.fixture
def way(tmp_path):
    """The four sinks: `begin(sink, url, size, sha)`, and `took(sink)`, the
    bytes that reached it."""
    nb.ota_cancel()
    nb._slot_reset()
    nb._inst_part(cap=1310720)
    nb._c6(enabled=True)
    path = str(tmp_path / "new.bin")
    scripts = []

    def serve(blob, *says):
        scripts.append(Script(blob, *says))
        return scripts[-1]

    def begin(sink, url, size, sha):
        if sink == "file":
            nb.ota_dl_file(url, size, sha, path)
        elif sink == "installer":           # a one-slot board's
            nb._slot_reset(cap=0)
            nb._installer(3)
            nb.ota_dl_installer(url, size, sha, SPEAKS)
        else:
            nb.ota_dl_begin(url, size, sha, {"slot": 1, "c6": 2}[sink])

    def took(sink):
        if sink == "file":
            return Path(path).read_bytes() if Path(path).exists() else b""
        return {"slot": lambda: nb._slot()[0], "installer": nb._inst_part,
                "c6": lambda: nb._c6_record()[0]}[sink]()

    yield types.SimpleNamespace(serve=serve, begin=begin, took=took, path=path)
    nb.ota_cancel()
    nb.net_vm_stop()
    nb._c6(enabled=False)
    nb._installer(0)
    nb._slot_reset()
    nb._inst_part(cap=1310720)
    for s in scripts:
        s.end()


def drive(skip=0, chunk=16384, most=4000):
    """Steps to the download's end, the clock moved on by `skip` ms after
    each: (its last answer, the clock's ms it was `slow`)."""
    slow = 0
    for _ in range(most):
        k = nb.ota_dl_step(chunk)
        if k <= 0:
            return k, slow
        if nb.ota_state()[7]:
            slow += skip
        nb._skew_clock(skip)
    raise AssertionError("the download never ended")


@pytest.mark.parametrize("sink", SINKS)
def test_a_server_that_closes_at_every_4_kb_serves_it_whole(way, sink):
    blob = image()
    srv = way.serve(blob, part(4096))
    way.begin(sink, srv.url, len(blob), hashlib.sha256(blob).hexdigest())
    assert drive()[0] == 0 and nb.ota_dl_finish(), nb._ota_err()
    assert way.took(sink) == blob
    assert srv.starts == list(range(0, len(blob), 4096)), "each byte asked for once"


@pytest.mark.parametrize("sink", SINKS)
@pytest.mark.parametrize("end", ["close", "reset", "hang"])
def test_a_connection_that_ends_in_the_middle_goes_on(way, sink, end):
    blob = image()
    srv = way.serve(blob, part(11111, end), part())
    way.begin(sink, srv.url, len(blob), hashlib.sha256(blob).hexdigest())
    k, slow = drive(skip=1000)
    assert k == 0 and nb.ota_dl_finish(), nb._ota_err()
    assert way.took(sink) == blob and len(srv.starts) == 2
    # a reset may drop what the socket still held: those bytes are asked for again
    assert srv.starts[1] == 11111 or (end == "reset" and srv.starts[1] < 11111)
    assert slow < 20000 and (end != "hang" or slow > 0)
    assert nb.ota_state()[7] == 0


def test_any_cuts_and_any_steps_give_the_same_bytes(way):
    rnd = random.Random(1229)
    for _ in range(12):
        blob = image(rnd.randrange(200, 60000))
        cuts = [part(rnd.randrange(0, 9000), rnd.choice(("close", "reset"))) for _ in range(6)]
        srv = way.serve(blob, *cuts, part())
        way.begin("slot", srv.url, len(blob), hashlib.sha256(blob).hexdigest())
        assert drive(skip=1000, chunk=rnd.choice((512, 4096, 16384)))[0] == 0
        assert nb.ota_dl_finish(), nb._ota_err()
        assert nb._slot()[0] == blob


@pytest.mark.parametrize("sink", SINKS)
def test_a_server_with_no_ranges_sends_it_all_and_what_is_here_is_passed_over(way, sink):
    blob = image()
    srv = way.serve(blob, part(20000), part(9000, ranges=False), part(ranges=False))
    way.begin(sink, srv.url, len(blob), hashlib.sha256(blob).hexdigest())
    assert drive(skip=200)[0] == 0 and nb.ota_dl_finish(), nb._ota_err()
    assert way.took(sink) == blob
    assert srv.starts == [0, 20000, 20000]


def test_whole_answers_that_never_get_further_end_the_download(way):
    blob = image()
    srv = way.serve(blob, part(20000), part(9000, ranges=False))
    way.begin("slot", srv.url, len(blob), hashlib.sha256(blob).hexdigest())
    assert drive(skip=1000)[0] == -1
    assert nb._ota_err() == TOO_WEAK and len(srv.starts) == 6


@pytest.mark.parametrize("sink", SINKS)
@pytest.mark.parametrize("other", [
    {"etag": '"b"'}, {"total": 30001}, {"total": 29999}, {"off": 1}, {"off": -1},
    {"ranges": False, "etag": '"b"'}, {"ranges": False, "total": 30001}])
def test_another_file_the_second_time_ends_it(way, sink, other):
    blob = image()
    srv = way.serve(blob, part(20000, etag='"a"'), part(**dict({"etag": '"a"'}, **other)))
    way.begin(sink, srv.url, len(blob), hashlib.sha256(blob).hexdigest())
    before = _held()
    assert drive()[0] == -1
    assert nb._ota_err() == CHANGED and not nb.ota_dl_finish()
    assert _held() < before and not Path(way.path).exists()


def test_the_digest_has_the_last_word_on_a_file_that_changed_unsaid(way):
    blob = image()
    other = blob[:15000] + bytes(b ^ 1 for b in blob[15000:])
    srv = way.serve(blob, part(20000), part(blob=other))
    way.begin("slot", srv.url, len(blob), hashlib.sha256(blob).hexdigest())
    assert drive()[0] == 0
    assert not nb.ota_dl_finish() and nb._ota_err() == "sha256 mismatch"


def test_a_weak_etag_is_the_same_file(way):
    blob = image()
    srv = way.serve(blob, part(20000, etag='"a"'), part(etag='W/"a"'))
    way.begin("slot", srv.url, len(blob), hashlib.sha256(blob).hexdigest())
    assert drive()[0] == 0 and nb.ota_dl_finish()


def test_with_no_digest_it_goes_on_only_by_an_etag(way):
    blob = image()
    for tags, ok in ((('"a"', '"a"'), True), (('"a"', None), False), ((None, None), None)):
        srv = way.serve(blob, part(20000, etag=tags[0]), part(etag=tags[1]))
        way.begin("slot", srv.url, len(blob), "")
        k = drive()[0]
        if ok:
            assert k == 0 and nb.ota_dl_finish() and nb._slot()[0] == blob
        elif ok is False:
            assert k == -1 and nb._ota_err() == CHANGED
        else:                               # as a download always ended
            assert k == 0 and not nb.ota_dl_finish()
            assert nb._ota_err() == "size 20000/30000" and srv.starts == [0]


def test_a_file_served_whole_and_short_is_no_broken_connection(way):
    blob = image()
    srv = way.serve(blob, part())
    way.begin("slot", srv.url, len(blob) + 10, hashlib.sha256(blob).hexdigest())
    assert drive()[0] == 0 and not nb.ota_dl_finish()
    assert nb._ota_err() == "size 30000/30010" and srv.starts == [0]


def test_a_server_in_trouble_is_asked_again_and_a_refusal_is_not(way):
    blob = image()
    srv = way.serve(blob, part(20000), part(status=503), part(status=429), part())
    way.begin("slot", srv.url, len(blob), hashlib.sha256(blob).hexdigest())
    assert drive(skip=100)[0] == 0 and nb.ota_dl_finish()
    srv = way.serve(blob, part(20000), part(status=404))
    way.begin("slot", srv.url, len(blob), hashlib.sha256(blob).hexdigest())
    assert drive(skip=100)[0] == -1
    assert nb._ota_err() == "http 404" and srv.starts == [0, 20000]


def test_the_waits_grow_and_two_quiet_minutes_end_it(way):
    blob = image()
    srv = way.serve(blob, part(20000), part(0, "reset"))
    way.begin("file", srv.url, len(blob), hashlib.sha256(blob).hexdigest())
    clock = nb._lib().moy_net_ms
    clock.restype = ctypes.c_uint32
    at, t0 = [], clock()
    for _ in range(4000):
        n = len(srv.starts)
        k = nb.ota_dl_step(16384)
        t = clock() - t0
        at += [t] * (len(srv.starts) - n)
        if k < 0:
            break
        nb._skew_clock(250)
    assert nb._ota_err() == TOO_WEAK and not Path(way.path).exists()
    assert 120000 <= t < 124000, t
    gaps = [round((b - a) / 1000) for a, b in zip(at, at[1:])]
    assert len(gaps) >= 6 and gaps == sorted(gaps), gaps
    assert gaps[0] <= 2 and 15 <= gaps[-1] <= 18, gaps


def test_a_lost_join_is_waited_for_and_the_download_goes_on_at_once(way):
    """The station itself down for the 58 s a weak board may take to join:
    nothing is asked of the server meanwhile, and the first try follows the
    address, not a wait that had grown."""
    blob = image()
    srv = way.serve(blob, part(20000), part())
    clock = nb._lib().moy_net_ms
    clock.restype = ctypes.c_uint32
    nb._station(True)
    nb._link("192.0.2.7")
    try:
        way.begin("slot", srv.url, len(blob), hashlib.sha256(blob).hexdigest())
        while nb.ota_state()[2] < 16384:
            assert nb.ota_dl_step(16384) == 1
        nb._link(None)
        t0 = clock()
        while clock() - t0 < 58000:
            assert nb.ota_dl_step(16384) == 1, nb._ota_err()
            nb._skew_clock(500)
        assert srv.starts == [0] and nb.ota_state()[7] == 1
        nb._link("192.0.2.7")
        t0 = clock()
        while len(srv.starts) < 2:
            assert nb.ota_dl_step(16384) == 1
        assert clock() - t0 < 1000
        assert drive()[0] == 0 and nb.ota_dl_finish(), nb._ota_err()
        assert nb._slot()[0] == blob and srv.starts == [0, 20000]
    finally:
        nb._station(False)
        nb._link(None)


def test_a_join_that_never_comes_back_ends_it_after_two_minutes(way):
    blob = image()
    srv = way.serve(blob, part(20000), part())
    clock = nb._lib().moy_net_ms
    clock.restype = ctypes.c_uint32
    nb._station(True)
    nb._link("192.0.2.7")
    try:
        way.begin("slot", srv.url, len(blob), hashlib.sha256(blob).hexdigest())
        while nb.ota_state()[2] < 16384:
            assert nb.ota_dl_step(16384) == 1
        nb._link(None)
        t0 = clock()
        assert drive(skip=500)[0] == -1
        assert nb._ota_err() == TOO_WEAK and 119000 < clock() - t0 < 124000
        assert srv.starts == [0]
    finally:
        nb._station(False)
        nb._link(None)


def test_a_new_byte_starts_the_waits_and_the_two_minutes_over(way):
    """Five minutes on a connection that brings a little and hangs."""
    blob = image(14000)
    srv = way.serve(blob, part(700, "hang"))
    way.begin("slot", srv.url, len(blob), hashlib.sha256(blob).hexdigest())
    k, slow = drive(skip=5000)
    assert k == 0 and nb.ota_dl_finish(), nb._ota_err()
    assert nb._slot()[0] == blob and len(srv.starts) == 20 and slow > 180000


def test_a_step_never_waits_for_the_network(way):
    import time
    blob = image()
    srv = way.serve(blob, part(100, "hang"))
    way.begin("slot", srv.url, len(blob), hashlib.sha256(blob).hexdigest())
    for _ in range(12):
        t0 = time.monotonic()
        assert nb.ota_dl_step(16384) == 1
        assert time.monotonic() - t0 < 1.0
    assert nb.ota_state()[7] == 0
    nb._skew_clock(5000)
    nb.ota_dl_step(16384)
    assert nb.ota_state()[7] == 1, "quiet for four seconds: slow"


def test_a_connection_that_trickles_holds_no_step(way):
    import time

    def trickle(srv, c, at):
        c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(srv.blob))
        for i in range(0, len(srv.blob), 200):
            c.sendall(srv.blob[i:i + 200])
            time.sleep(0.02)
        c.close()
    blob = image(12000)
    srv = way.serve(blob, trickle)
    way.begin("slot", srv.url, len(blob), hashlib.sha256(blob).hexdigest())
    longest = 0
    while True:
        t0 = time.monotonic()
        k = nb.ota_dl_step(16384)
        longest = max(longest, time.monotonic() - t0)
        if k <= 0:
            break
    assert k == 0 and nb.ota_dl_finish() and nb._slot()[0] == blob
    assert longest < 0.6, longest


@pytest.mark.parametrize("when", ["hanging", "waiting", "asked", "answered"])
@pytest.mark.parametrize("sink", SINKS)
def test_a_cancel_is_taken_at_every_moment_and_gives_all_back(way, sink, when):
    blob = image()
    srv = way.serve(blob, part(20000, "hang" if when == "hanging" else "close"), part(0, "hang"))
    sha = hashlib.sha256(blob).hexdigest()
    way.begin(sink, srv.url, len(blob), sha)
    nb.ota_cancel()                         # the radio's chunk, made once
    rest = _held()
    srv.starts.clear()
    srv.says.insert(0, part(20000, "hang" if when == "hanging" else "close"))
    way.begin(sink, srv.url, len(blob), sha)
    lib = nb._lib()
    steps = {"hanging": 2, "waiting": 3, "asked": 4, "answered": 6}[when]
    for _ in range(steps):
        assert nb.ota_dl_step(16384) == 1
    nb.ota_cancel()
    assert nb.ota_dl_step(16384) == 0 and nb.ota_state()[0] == 0
    lib.moy_fetch_run()                     # a try nobody waits for frees itself
    assert _held() - rest < 256, when
    assert not Path(way.path).exists()
    # ...and the next download has its client
    ok = way.serve(blob, part())
    way.begin(sink, ok.url, len(blob), sha)
    assert drive()[0] == 0 and nb.ota_dl_finish() and way.took(sink) == blob


@pytest.mark.parametrize("size", ["tdeck_320x240_fs1_dark", "guition_320x480_tapfloor_dark",
                                  "guition_p4_800x1280_upright"])
def test_the_screen_says_it_is_slow_while_it_is_and_keeps_its_cancel(size, tmp_path, monkeypatch):
    ws = shots._build(shots.CONFIGS[size], tmp_path / "carts")
    u = ws.update_ui
    u.open_update_online()
    monkeypatch.setattr(type(ws.updater), "dl_done", 1000 << 10, raising=False)
    monkeypatch.setattr(type(ws.updater), "dl_total", 3000 << 10, raising=False)
    for slow in (False, True, False):
        monkeypatch.setattr(type(ws.updater), "slow", slow, raising=False)
        u._upd_phase = "downloading"
        draw(u, 3)
        assert (update_ui.SLOW in u._screen()[1]) == slow
        with said() as got:
            draw(u, 3)
        assert (("label", update_ui.SLOW) in [g[:2] for g in got]) == slow
        x, y, w, h = button(u, "leave")
        assert x >= 0 and x + w <= ws.layout.w and y + h <= ws.layout.h
