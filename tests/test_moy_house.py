"""The console as a device in the house's Home Assistant (native/moy_net/
moy_house.h), against a client written here from the protocol's description:
the page's pairing, the dial back, what is listed, wishes, states, and who is
turned away. Beside it the fuzz walk of the bytes (fuzz_house.c)."""

import os
import shutil
import socket
import struct
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NET = os.path.join(ROOT, "native", "moy_net")
SPINE = os.path.join(ROOT, "native", "moy_spine")
sys.path[:0] = [os.path.join(ROOT, "runtime", "host"), os.path.join(ROOT, "runtime")]

import base64  # noqa: E402
import ctypes  # noqa: E402
import hashlib  # noqa: E402
import hmac  # noqa: E402

from cryptography.hazmat.primitives import serialization as ser  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import x25519  # noqa: E402
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305  # noqa: E402

import moy_evq  # noqa: E402
import moy_http as N  # noqa: E402
import moy_http_face  # noqa: E402
import moy_lease  # noqa: E402

APP = 7
NAME = b"house-app"                     # APP's id
SPEAKER, SCREEN, MESSAGE = 1, 2, 4
OFF, UNPAIRED, AWAY, HERE, OLD = range(5)
SHOWN, PAIRED, TIME, FAILED = 1, 2, 3, 4


def field(f, v):
    """One protobuf field: an int a varint, a float fixed, bytes and str lengths."""
    if isinstance(v, float):
        return varint(f << 3 | 5) + struct.pack("<f", v)
    if isinstance(v, int):
        return varint(f << 3) + varint(v)
    b = v.encode() if isinstance(v, str) else v
    return varint(f << 3 | 2) + varint(len(b)) + b


def key(n):
    return varint(1 << 3 | 5) + struct.pack("<I", n)


def varint(v):
    out = b""
    while v > 127:
        out += bytes((v & 127 | 128,))
        v >>= 7
    return out + bytes((v,))


def fields(b):
    """A message's fields: [(number, value)]."""
    out, i = [], 0

    def take():
        nonlocal i
        v = shift = 0
        while True:
            c = b[i]
            i += 1
            v |= (c & 127) << shift
            shift += 7
            if c < 128:
                return v
    while i < len(b):
        t = take()
        if t & 7 == 0:
            out.append((t >> 3, take()))
        elif t & 7 == 5:
            out.append((t >> 3, b[i:i + 4]))
            i += 4
        else:
            n = take()
            out.append((t >> 3, b[i:i + n]))
            i += n
    return out


class House:
    """The client's end on one socket; the console's pass is driven between."""

    def __init__(self, sock, typed):
        self.s, self.buf = sock, b""
        self.psk = base64.b64decode(typed)
        sock.settimeout(0.02)

    def mix(self, data, n=2):
        t = hmac.digest(self.ck, data, "sha256")
        out, last = [], b""
        for i in range(n):
            last = hmac.digest(t, last + bytes((i + 1,)), "sha256")
            out.append(last)
        self.ck = out[0]
        return out[1:]

    def hash(self, data):
        self.h = hashlib.sha256(self.h + data).digest()

    def raw(self, body):
        self.s.sendall(b"\1" + struct.pack(">H", len(body)) + body)

    def frame(self, passes=200):
        """The next frame's body, None where the console closed."""
        for _ in range(passes):
            if len(self.buf) >= 3:
                n = struct.unpack(">H", self.buf[1:3])[0]
                if len(self.buf) >= 3 + n:
                    assert self.buf[0] == 1
                    body, self.buf = self.buf[3:3 + n], self.buf[3 + n:]
                    return body
            run()
            try:
                got = self.s.recv(4096)
            except socket.timeout:
                continue
            except ConnectionError:
                return None
            if not got:
                return None
            self.buf += got
        raise AssertionError("no frame")

    def hello(self):
        """The handshake: its server hello's texts, or the refusal."""
        self.h = self.ck = hashlib.sha256(b"Noise_NNpsk0_25519_ChaChaPoly_SHA256").digest()
        self.hash(b"NoiseAPIInit\0\0")
        h, k = self.mix(self.psk, 3)
        self.hash(h)
        e = x25519.X25519PrivateKey.generate()
        pub = e.public_key().public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw)
        self.hash(pub)
        k, = self.mix(pub)
        tag = ChaCha20Poly1305(k).encrypt(bytes(12), b"", self.h)
        self.hash(tag)
        self.raw(b"")
        self.raw(b"\0" + pub + tag)
        said = self.frame()
        got = self.frame()
        if got is None or got[0] != 0:
            return got
        self.hash(got[1:33])
        self.mix(got[1:33])
        k, = self.mix(e.exchange(x25519.X25519PublicKey.from_public_bytes(got[1:33])))
        ChaCha20Poly1305(k).decrypt(bytes(12), got[33:49], self.h)
        up, = self.mix(b"")
        self.up, self.down, self.n = ChaCha20Poly1305(self.ck), ChaCha20Poly1305(up), [0, 0]
        return said[1:].split(b"\0")[:2]

    def send(self, kind, m=b""):
        p = struct.pack(">HH", kind, len(m)) + m
        self.raw(self.up.encrypt(struct.pack("<IQ", 0, self.n[0]), p, None))
        self.n[0] += 1

    def next(self):
        """The next message: (type, its fields)."""
        body = self.frame()
        if body is None:
            return None
        p = self.down.decrypt(struct.pack("<IQ", 0, self.n[1]), body, None)
        self.n[1] += 1
        kind, n = struct.unpack(">HH", p[:4])
        assert len(p) == 4 + n
        return kind, fields(p[4:])

    def arrive(self, dials=True):
        """What Home Assistant asks for as it sets a device up."""
        self.send(1, field(1, "Home Assistant 2026.12.4") + (field(4, 1) if dials else b""))
        assert self.next()[0] == 2
        self.send(9)
        info = dict(self.next()[1])
        self.send(11)
        listed = []
        while True:
            m = self.next()
            if m[0] == 19:
                break
            listed.append(m)
        self.send(20)
        return info, listed


def run(ms=0):
    return moy_http_face._lib().moy_house_host_pass(ms)


def words():
    """The app's next wish."""
    buf = bytearray(1600)
    n = N.house_read(APP, buf)
    assert n >= 0
    return bytes(buf[:n]).decode()


@pytest.fixture
def ports():
    """The page's port, and the one above it, the house's, listening."""
    lib = moy_http_face._lib()
    port = ctypes.c_uint16.in_dll(lib, "moy_house_host_port")
    was = port.value
    for p in range(26053, 26253, 2):
        ha = socket.socket()
        ha.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            ha.bind(("127.0.0.1", p + 1))
            break
        except OSError:
            ha.close()
    ha.listen(2)
    ha.settimeout(5)
    port.value = p
    N.house_as("moybyte-c1d2e3", "Kitchen Moybyte", "guition_s3", "0.21.0")
    moy_evq.open(APP, NAME.decode())
    moy_evq.open(APP + 1, "other-app")
    yield p, ha
    N.house_forget()
    N.house_pair_stop()
    N.house_close(APP)
    N.house_close(APP + 1)
    while run():
        pass
    moy_evq.close(APP)
    moy_evq.close(APP + 1)
    ha.close()
    port.value = was


def pair(p, things=SPEAKER | SCREEN | MESSAGE, dials=True):
    assert N.house_open(APP, things) == 0
    assert N.house_state(APP) == UNPAIRED
    typed = N.house_pair()
    assert len(typed) == 44 and N.house_pairing() == SHOWN
    run()
    h = House(socket.create_connection(("127.0.0.1", p)), typed)
    name, mac = h.hello()
    assert (name, len(mac)) == (b"moybyte-c1d2e3", 12)
    return h, typed, h.arrive(dials)


def states(h):
    got = [h.next(), h.next()]
    assert [k for k, _ in got] == [64, 24]
    return [dict(f) for _, f in got]


def test_a_pairing_then_the_console_dials(ports):
    p, ha = ports
    h, typed, (info, listed) = pair(p)
    assert info[2] == b"moybyte-c1d2e3" and info[13] == b"Kitchen Moybyte" and info[27] == 1
    assert [k for k, _ in listed] == [63, 15, 41]
    speaker, screen = states(h)
    assert speaker[2] == 1 and struct.unpack("<f", speaker[3])[0] == 1.0 and screen[2] == 1
    assert N.house_pairing() == PAIRED and N.house_state(APP) == HERE
    assert N.house_met() == "Home Assistant 2026.12.4"
    # The page's port is shut, and a house that goes is called back.
    N.house_pair_stop()
    run()
    with pytest.raises(ConnectionRefusedError):
        socket.create_connection(("127.0.0.1", p))
    h.s.close()
    while N.house_state(APP) == HERE:
        run()
    assert N.house_state(APP) == AWAY
    ha.setblocking(False)
    for _ in range(200):
        run(50)
        try:
            c, _ = ha.accept()
            break
        except BlockingIOError:
            pass
    h = House(c, typed)
    assert h.hello()[0] == b"moybyte-c1d2e3"
    h.arrive()
    states(h)
    assert N.house_state(APP) == HERE
    # Closed by its app, it says goodbye.
    assert N.house_close(APP) == 0
    assert h.next() == (5, []) and h.next() is None


def test_wishes_come_as_words_and_states_go_back(ports):
    h, _, _ = pair(ports[0])
    states(h)
    url = "http://10.0.0.2:8123/api/tts_proxy/a b.mp3"
    h.send(65, key(1) + field(4, 1) + field(5, 0.4) + field(6, 1) + field(7, url) + field(8, 1)
           + field(9, 1))
    h.send(32, key(2) + field(2, 1) + field(3, 0))
    h.send(42, key(3) + field(2, field(4, "Door")) + field(2, field(4, "Čeka te neko")))
    h.send(65, key(1) + field(2, 1) + field(3, 2))
    h.send(7)
    assert h.next() == (8, [])
    assert words() == "want=play announce=1 url=http://10.0.0.2:8123/api/tts_proxy/a%20b.mp3"
    assert words() == "want=volume to=40"
    assert words() == "want=screen on=0"
    assert words() == "want=message title=Door text=%c4%8ceka%20te%20neko"
    assert words() == "want=stop" and words() == ""
    assert N.house_say(APP, 2, 40, -1, 0, -1) == 0
    speaker, screen = states(h)
    assert speaker[2] == 2 and abs(struct.unpack("<f", speaker[3])[0] - 0.4) < 1e-6
    assert 2 not in screen                          # off goes unsaid
    assert N.house_say(APP, 0, -1, -1, -1, -1) == -22 and N.house_say(APP + 1, 1, -1, -1, -1, -1) == -22


def test_a_long_message_is_cut_to_whole_letters(ports):
    h, _, _ = pair(ports[0])
    states(h)
    h.send(42, key(3) + field(2, field(4, "T" * 90)) + field(2, field(4, "x" + "č" * 300)))
    h.send(7)
    assert h.next() == (8, [])
    assert words() == "want=message title=%s text=x%s" % ("T" * 63, "%c4%8d" * 127)


@pytest.mark.parametrize("url", ["http://127.0.0.1/a", "http://localhost:8080/a", "http://0x7f.1/a", "http://0/a",
                                 "http://moybyte-c1d2e3.local/a", "http://moybyte-c1d2e3/a"])
def test_an_address_of_the_console_is_no_wish(ports, url):
    h, _, _ = pair(ports[0])
    states(h)
    h.send(65, key(1) + field(6, 1) + field(7, url))
    h.send(65, key(1) + field(6, 1) + field(7, "http://moybyte-c1d2e3x/a"))
    h.send(7)
    assert h.next() == (8, []) and words() == "want=play announce=0 url=http://moybyte-c1d2e3x/a"


def test_only_what_the_app_offers_is_listed_and_wished(ports):
    h, _, (_, listed) = pair(ports[0], MESSAGE)
    assert [k for k, _ in listed] == [41]
    h.send(65, key(1) + field(2, 1) + field(3, 2))
    h.send(7)
    assert h.next() == (8, []) and words() == ""


def test_the_wrong_key_and_the_plain_are_turned_away(ports):
    p, _ = ports
    assert N.house_open(APP, SPEAKER) == 0
    typed = N.house_pair()
    run()
    h = House(socket.create_connection(("127.0.0.1", p)), base64.b64encode(bytes(32)).decode())
    assert h.hello() == b"\1Handshake MAC failure" and h.frame() is None
    c = socket.create_connection(("127.0.0.1", p))
    h = House(c, typed)
    c.sendall(b"\0\1\1plain")
    assert h.frame() == b"\1encrypted only" and h.frame() is None   # what has Home Assistant ask for the key
    # A length no caller has a right to before the key.
    h = House(socket.create_connection(("127.0.0.1", p)), typed)
    h.s.sendall(b"\1\xff\xff" + bytes(3000))
    assert h.frame() is None
    assert N.house_pairing() == SHOWN and N.house_state(APP) == UNPAIRED
    h = House(socket.create_connection(("127.0.0.1", p)), typed)
    assert h.hello()[0] == b"moybyte-c1d2e3"        # the page still takes the right one
    h.arrive()
    assert h.next()[0] == 64 and N.house_state(APP) == HERE


def test_a_message_too_long_ends_the_connection(ports):
    h, _, _ = pair(ports[0])
    states(h)
    h.send(70, bytes(9000))
    assert h.frame() is None and N.house_state(APP) == AWAY


def test_an_older_home_assistant_is_named(ports):
    h, _, _ = pair(ports[0], dials=False)
    states(h)
    assert N.house_state(APP) == HERE
    N.house_pair_stop()
    h.s.close()
    while N.house_state(APP) == HERE:
        run()
    assert N.house_state(APP) == OLD


def test_one_app_at_a_time_and_the_key_goes(ports):
    assert N.house_open(APP, SPEAKER) == 0
    assert N.house_open(APP + 1, SPEAKER) == -16
    assert N.house_open(APP, 0) == -22 and N.house_open(APP, 8) == -22
    N.house_close(APP)
    assert N.house_pair() == ""                     # nobody offers a thing
    h, _, _ = pair(ports[0])
    states(h)
    N.house_pair_stop()
    N.house_forget()
    assert N.house_state(APP) in (HERE, UNPAIRED)
    assert h.next() == (5, []) and h.next() is None
    assert N.house_state(APP) == UNPAIRED


def test_the_consoles_name_loads_no_radio(ports):
    """The radio's address loads its driver, 38 KB on a board: it is asked for
    once a program opens the house, never at the boot, where the names are set."""
    macs = ctypes.c_int.in_dll(moy_http_face._lib(), "moy_house_host_macs")
    macs.value = 0
    N.house_as("moybyte-c1d2e3", "Kitchen Moybyte", "guition_s3", "0.21.0")
    assert macs.value == 0
    assert N.house_open(APP, SPEAKER) == 0
    assert macs.value == 1


def test_the_radio_is_the_apps_while_it_is_open(ports):
    w = moy_lease.Wifi()
    assert N.house_open(APP, SPEAKER) == 0 and w.held("house")
    N.house_close(APP)
    assert not w.held("house")


def test_the_fuzz_walk_holds_under_the_sanitizers(tmp_path):
    cc = shutil.which(os.environ.get("CC", "cc"))
    if cc is None:
        pytest.skip("no C compiler")
    exe = str(tmp_path / "fuzz_house")
    build = subprocess.run(
        [cc, "-std=c99", "-g", "-O1", "-fsanitize=address,undefined",
         "-fno-sanitize-recover=all", "-I", NET, "-I", SPINE, "-I", os.path.join(NET, "monocypher"),
         "-I", os.path.join(NET, "..", "moy_kernel"),
         os.path.join(NET, "fuzz_house.c"), os.path.join(NET, "moy_house_wire.c"),
         os.path.join(NET, "monocypher", "monocypher.c"), os.path.join(SPINE, "moy_sha256.c"),
         "-o", exe], capture_output=True, text=True)
    assert build.returncode == 0, build.stderr
    out = subprocess.run([exe, "7", "60000"], capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stderr[-2000:]
