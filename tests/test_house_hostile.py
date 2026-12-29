"""The console's device in Home Assistant (native/moy_net/moy_house.h) against
a peer that means harm: one that replays, drops, floods and lies, before,
during and after a pairing. Beside it fuzz_house_life.c walks its life."""

import base64
import ctypes
import os
import resource
import shutil
import socket
import struct
import subprocess
import time

import pytest

import test_moy_house as H
from test_app_secrets import ws  # noqa: F401 -- a fixture
from test_moy_house import APP, AWAY, HERE, SHOWN, SPEAKER, UNPAIRED, N, field, key, pair, ports, run, states, words  # noqa: F401


def gone(sock, seconds):
    """Whether the console closes `sock` within `seconds`, its passes driven."""
    sock.settimeout(0.02)
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        run()
        try:
            if not sock.recv(4096):
                return True
        except socket.timeout:
            pass
        except ConnectionError:
            return True
    return False


class Recorder(H.House):
    def raw(self, body):
        self.sent = getattr(self, "sent", b"") + b"\1" + struct.pack(">H", len(body)) + body
        super().raw(body)


def replayed(p):
    """A stranger's connection past the handshake, by what a listener heard."""
    assert N.house_open(APP, SPEAKER) == 0
    typed = N.house_pair()
    run()
    h = Recorder(socket.create_connection(("127.0.0.1", p)), typed)
    h.hello()
    heard = h.sent
    h.s.close()
    c = socket.create_connection(("127.0.0.1", p))
    for _ in range(20):
        run()
    c.sendall(heard)
    for _ in range(50):
        run()
    return c


def test_a_replayed_handshake_gets_no_more_time_than_a_silent_caller(ports):  # noqa: F811
    """A first handshake message counts again under its key; whoever sends it
    has proven nothing until a sealed body opens. A byte now and then, or
    lengths passed over unread, must not keep the connection."""
    c = replayed(ports[0])
    end, shut = time.monotonic() + 13, False
    while time.monotonic() < end and not shut:
        try:
            c.sendall(b"\1\xff\xff" + bytes(0xffff))
        except OSError:
            shut = True
        shut = shut or gone(c, 0.5)
    assert shut, "a caller with no key holds the one connection for good"


def test_a_message_taken_out_on_the_way_is_noticed(ports):  # noqa: F811
    """Sealed bodies are counted, so one that never came ends the session.
    One passed over unread is counted on its head alone, which anybody can
    write."""
    h, _, _ = pair(ports[0])
    states(h)
    h.n[0] += 1                                     # this one the man between kept
    h.raw(bytes(3000))                              # and wrote this, for the count
    try:
        h.send(65, key(1) + field(4, 1) + field(5, 0.9))
        h.send(7)
        h.next()
    except (OSError, AssertionError):
        pass
    assert words() == "", "a wish counted after one that was taken out"


def test_a_key_that_does_not_read_opens_nothing(ports):  # noqa: F811
    p, ha = ports
    lib = H.moy_http_face._lib()
    lib.moy_vault_house_set.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
    assert lib.moy_vault_house_set(b"!", b"127.0.0.1") == 0
    assert N.house_open(APP, SPEAKER) == 0
    ha.setblocking(False)
    c = None
    for _ in range(100):
        run(20)
        try:
            c, _ = ha.accept()
            break
        except BlockingIOError:
            pass
    if c is not None:
        try:
            got = H.House(c, base64.b64encode(bytes(32)).decode()).hello()
        except OSError:
            got = None
        assert not isinstance(got, list), "32 zeros are the key of a console whose own does not read"


def test_a_new_key_ends_who_came_by_the_old_one(ports):  # noqa: F811
    """The page asked for a new key while one is half way in with the last:
    it is not paired by that, and the new key is not kept as proven."""
    assert N.house_open(APP, SPEAKER) == 0
    old = N.house_pair()
    run()
    h = H.House(socket.create_connection(("127.0.0.1", ports[0])), old)
    h.hello()
    new = N.house_pair()
    assert new != old
    try:
        h.arrive()
    except (AssertionError, TypeError, OSError):
        pass
    for _ in range(20):
        run()
    assert N.house_pairing() == SHOWN and N.house_state(APP) == UNPAIRED


@pytest.mark.parametrize("url", ["/sd/moybyte/wifi.json", "file:///flash/x", "x.mp3", "ftp://10.0.0.2/a",
                                 "http:///x", "HTTP:x"])
def test_only_a_web_address_is_a_wish_to_play(ports, url):  # noqa: F811
    h, _, _ = pair(ports[0])
    states(h)
    h.send(65, key(1) + field(6, 1) + field(7, url) + field(8, 1) + field(9, 1))
    h.send(7)
    assert h.next() == (8, []) and words() == ""


@pytest.mark.parametrize("raw", [b"\xff\xfe", b"caf\xc3", b"\xed\xa0\x80", b"\xc0\xaf", b"\xf5\x80\x80\x80"])
def test_a_text_that_is_no_text_never_reaches_the_app(ports, raw):  # noqa: F811
    from runtime import dev_house
    h, _, _ = pair(ports[0])
    states(h)
    h.send(42, key(3) + field(2, field(4, raw)) + field(2, field(4, "x")))
    h.send(7)
    assert h.next() == (8, [])
    for w in words().split(" "):
        dev_house._text(w)


def test_a_name_that_is_no_text_is_no_name(ports):  # noqa: F811
    h, _, _ = pair(ports[0])
    states(h)
    h.send(1, field(1, b"Home\xff\xff"))
    h.next()
    assert N.house_met() in ("", "Home Assistant 2026.12.4")


def test_an_open_that_fails_leaves_nothing_held(ports):  # noqa: F811
    lib = H.moy_http_face._lib()
    lib.moy_vault_house_set.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
    lib.moy_vault_house_set(base64.b64encode(bytes(range(32))), b"127.0.0.1")
    was = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (3, was[1]))
    try:
        rc = N.house_open(APP, SPEAKER)
    finally:
        resource.setrlimit(resource.RLIMIT_NOFILE, was)
    assert rc < 0
    try:
        assert not H.moy_lease.Wifi().held("house"), "the radio is held for an app that has nothing"
        assert N.house_open(APP + 1, SPEAKER) == 0, "nobody else may offer the console any more"
    finally:
        N.house_close(APP + 1)


def test_strangers_who_wait_do_not_keep_the_person_out(ports):  # noqa: F811
    """Three silent callers before the person's Home Assistant: a page of five
    minutes is not theirs."""
    p, _ = ports
    assert N.house_open(APP, SPEAKER) == 0
    typed = N.house_pair()
    run()
    held = [socket.create_connection(("127.0.0.1", p)) for _ in range(3)]
    try:
        t = time.monotonic()
        h = H.House(socket.create_connection(("127.0.0.1", p)), typed)
        h.raw(b"")
        while time.monotonic() - t < 40:
            run()
            try:
                if h.s.recv(64):
                    break
            except socket.timeout:
                pass
        assert time.monotonic() - t < 8, "%.0f s until it was heard" % (time.monotonic() - t)
    finally:
        for c in held:
            c.close()


def test_wrong_keys_by_the_hundred_leave_the_page_as_it_was(ports):  # noqa: F811
    p, _ = ports
    assert N.house_open(APP, SPEAKER) == 0
    typed = N.house_pair()
    run()
    for i in range(200):
        c = socket.create_connection(("127.0.0.1", p))
        c.sendall(b"\1\0\0" + b"\1\0\x31\0" + bytes([i]) * 48)
        assert gone(c, 2)
        c.close()
    h = H.House(socket.create_connection(("127.0.0.1", p)), typed)
    assert h.hello()[0] == b"moybyte-c1d2e3"


def test_the_key_does_not_outlive_its_page(ws, ports, monkeypatch):  # noqa: F811
    from runtime import devices, pair_home
    monkeypatch.setattr(devices, "console", ws)
    ws.cart = None
    assert N.house_open(APP, SPEAKER) == 0
    p = ws.pair_home
    p.open(APP)
    p._on_beat()
    ws.frame(1 / 30)
    assert pair_home.s.key
    p.leave()
    ws.frame(1 / 30)
    assert not pair_home.s.key and p.ui._qr[1] is None


def test_a_disconnect_that_did_not_hold_is_not_called_one(ws, ports, monkeypatch):  # noqa: F811
    from runtime import devices, pair_home
    monkeypatch.setattr(devices, "console", ws)
    ws.cart = None
    h, _, _ = pair(ports[0])
    states(h)
    N.house_pair_stop()
    p = ws.pair_home
    p.open(APP)
    monkeypatch.setattr(pair_home._N, "house_forget", lambda: -12)  # the key is in flash still
    p.disconnect()
    assert p.why[0] != "Disconnected"
    monkeypatch.undo()
    p.leave()


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_its_life_holds_under_the_sanitizers(tmp_path, seed):
    cc = shutil.which(os.environ.get("CC", "cc"))
    if cc is None:
        pytest.skip("no C compiler")
    exe = str(tmp_path / "fuzz_house_life")
    native = os.path.join(H.ROOT, "native")
    build = subprocess.run(
        [cc, "-std=gnu99", "-g", "-O1", "-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
        + ["-I" + os.path.join(native, d) for d in ("moy_net", "moy_kernel", "moy_spine", "moy_net/monocypher")]
        + [os.path.join(native, *f.split("/")) for f in (
            "moy_net/fuzz_house_life.c", "moy_net/moy_house_wire.c", "moy_net/monocypher/monocypher.c",
            "moy_spine/moy_sha256.c")] + ["-o", exe], capture_output=True, text=True)
    assert build.returncode == 0, build.stderr
    out = subprocess.run([exe, str(seed), "300"], capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stderr[-2000:]
