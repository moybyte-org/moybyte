"""Unit tests for Zero Button Mode (device/zero_button.py)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "device"))
sys.path.insert(0, str(ROOT))

from runtime import host_app  # noqa: E402, F401 -- aliases bare runtime modules (ticks)
import zero_button as zb  # noqa: E402


class _FakeClock:
    def __init__(self, start=0):
        self.t = start

    def now(self):
        return self.t

    def advance(self, ms):
        self.t += ms


class _FakeLink:
    def __init__(self):
        self.ch = 1
        self.channels = []
        self.peers = []
        self.sent = []
        self.inbox = []

    def channel(self, ch=0):
        if ch > 0:
            self.ch = ch
            self.channels.append(ch)
        return self.ch

    def add_peer(self, mac):
        self.peers.append(bytes(mac))

    def send(self, mac, data):
        self.sent.append((bytes(mac), bytes(data), self.ch))
        return True

    def irecv(self, _timeout=0):
        if self.inbox:
            return self.inbox.pop(0)
        return (None, None)


def test_board_pins_known_and_unknown():
    assert zb.board_pins("c3_zero") == (9, 8, True, 1)
    assert zb.board_pins("xiao_zero") == (0, 21, True, 2)
    assert zb.board_pins("tdeck") is None
    assert zb.board_pins("unknown") is None


def test_frame_encode_decode_proto_3_and_4():
    body = zb.hello_body(1, "C3-ABCD")
    for proto in (3, 4):
        raw = zb.encode_frame(proto, body)
        assert raw[:4] == bytes((proto, 7, 42, 0))
        got = zb.decode_frame(raw)
        assert got == (proto, body)
    # Wrong port, wrong type, wrong magic, or unknown proto are rejected.
    assert zb.decode_frame(bytes((4, 7, 43, 0)) + body) is None
    assert zb.decode_frame(bytes((4, 5, 42, 0)) + body) is None
    assert zb.decode_frame(bytes((2, 7, 42, 0)) + body) is None
    assert zb.decode_frame(bytes((4, 7, 42, 0)) + b"XX123") is None


def test_triple_tap_trigger_debounce_and_window():
    clk = _FakeClock(1000)
    pressed = [False]
    trig = zb.ButtonTrigger(lambda: pressed[0], now_ms=clk.now)

    def tap(hold_ms=60, gap_ms=100):
        pressed[0] = True
        assert trig.poll() is False
        clk.advance(zb.DEBOUNCE_MS)
        hit = trig.poll()
        clk.advance(hold_ms)
        pressed[0] = False
        trig.poll()
        clk.advance(zb.DEBOUNCE_MS)
        trig.poll()
        clk.advance(gap_ms)
        return hit

    # Glitch shorter than DEBOUNCE_MS does not count.
    pressed[0] = True
    assert trig.poll() is False
    clk.advance(10)
    pressed[0] = False
    assert trig.poll() is False

    # Two taps within window, then long pause -> third tap starts a fresh window.
    assert tap(gap_ms=100) is False
    assert tap(gap_ms=2000) is False
    assert tap(gap_ms=100) is False
    # Two more taps within 1.5 s of that third tap complete the triple-tap.
    assert tap(gap_ms=100) is False
    assert tap(gap_ms=100) is True
    # Counter resets cleanly after firing.
    assert tap(gap_ms=100) is False


def test_button_session_scans_locks_presses_leds_and_exits():
    clk = _FakeClock(1000)
    link = _FakeLink()
    pressed = [False]
    led_log = []
    my_mac = b"\x88\x56\xa6\x76\xe5\x5c"
    host_mac = b"\xe0\x72\xa1\xcc\xe7\x08"

    sess = zb.ButtonSession(
        link, my_mac, 1, "C3-E55C",
        read_pressed=lambda: pressed[0],
        set_led=lambda on: led_log.append((clk.t, on)),
        now_ms=clk.now,
        sleep_ms=clk.advance,
    )
    sess.start()
    # 3 entry confirmation blinks
    assert sum(1 for _, on in led_log if on) == 3

    # Step 1: scans channel 1 and broadcasts MPJ on both proto 4 and proto 3.
    assert sess.step() is True
    assert link.ch == 1
    sent_protos = [frame[0] for _mac, frame, _ch in link.sent]
    assert sent_protos == [4, 3]

    # Advance past SCAN_DWELL_MS -> hops to channel 6.
    clk.advance(zb.SCAN_DWELL_MS)
    assert sess.step() is True
    assert link.ch == 6

    # Host answers on channel 6 with MPH beacon (proto 4) -> locks on!
    beacon = zb.encode_frame(4, b"MPH\x00\x00PARTY HOST")
    link.inbox.append((host_mac, beacon))
    clk.advance(10)
    assert sess.step() is True
    assert sess.host_mac == host_mac
    assert sess.host_proto == 4
    assert host_mac in link.peers

    # Channel stays locked on 6 past dwell time.
    clk.advance(zb.SCAN_DWELL_MS * 2)
    assert sess.step() is True
    assert link.ch == 6

    # Press BOOT -> the step that first sees it sends MPB down=1 (the leading
    # edge), then retries REPEAT_DELAY_MS later.
    link.sent.clear()
    pressed[0] = True
    sess.step()
    assert len(link.sent) == 1
    dst, raw, _ch = link.sent[0]
    assert dst == host_mac
    assert zb.decode_frame(raw) == (4, zb.button_body(1, 1, True))

    # The contact bounces: levels inside DEBOUNCE_MS of the edge are not taken.
    pressed[0] = False
    clk.advance(zb.POLL_MS)
    sess.step()
    pressed[0] = True
    clk.advance(zb.POLL_MS)
    sess.step()
    assert len(link.sent) == 1

    clk.advance(zb.REPEAT_DELAY_MS)
    sess.step()
    assert len(link.sent) == 2
    assert link.sent[1][1] == raw  # exact retry with same seq

    # Release BOOT -> sends down=0 at once, the press's lockout being over.
    clk.advance(zb.DEBOUNCE_MS)
    pressed[0] = False
    sess.step()
    assert zb.decode_frame(link.sent[-1][1]) == (4, zb.button_body(1, 1, False))

    # A tap shorter than the lockout: its release goes once the lockout ends.
    pressed[0] = True
    clk.advance(zb.DEBOUNCE_MS)
    sess.step()
    assert zb.decode_frame(link.sent[-1][1]) == (4, zb.button_body(2, 1, True))
    pressed[0] = False
    clk.advance(zb.POLL_MS)
    sess.step()
    assert zb.decode_frame(link.sent[-1][1]) == (4, zb.button_body(2, 1, True))
    clk.advance(zb.DEBOUNCE_MS)
    sess.step()
    assert zb.decode_frame(link.sent[-1][1]) == (4, zb.button_body(2, 1, False))

    # Host sends MPC LED strobe (led_mode=2) targeting our MAC.
    cmd = zb.encode_frame(4, b"MPC" + my_mac + bytes((0, 12, 2)) + b"ANA")
    link.inbox.append((host_mac, cmd))
    clk.advance(10)
    sess.step()
    assert sess.led_mode == 2

    # Host silence past HOST_TIMEOUT_MS drops lock and resumes channel scan.
    clk.advance(zb.HOST_TIMEOUT_MS + 10)
    sess.step()
    assert sess.host_mac is None
    assert sess.led_mode == 0

    # Holding BOOT for >= 5 s blinks twice and exits Button Mode (returns False).
    pressed[0] = True
    sess.step()
    clk.advance(zb.DEBOUNCE_MS)
    assert sess.step() is True
    clk.advance(zb.EXIT_HOLD_MS)
    before = sum(1 for _, on in led_log if on)
    assert sess.step() is False
    after = sum(1 for _, on in led_log if on)
    assert after - before >= 2
