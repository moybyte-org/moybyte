"""Zero Button Mode: turn a headless Zero into a wireless one-button controller.

On both Zero boards (c3_zero: BOOT GPIO9, LED GPIO8 active LOW; xiao_zero:
BOOT GPIO0, LED GPIO21 active LOW), triple-tapping BOOT within 1.5 s blinks the
LED three times, stops the store host / setup AP, and switches the radio into
ESP-NOW Button Mode over the console link's port 42 (T_PORT, magic "MP").

While unbonded, the board sweeps Wi-Fi channels 1..13 broadcasting MPJ hello
frames (speaking both protocol 4 and protocol 3) until a Moy Party Pack host
(moybyte-org/carts' `partypack`, from Get Carts) answers with MPH (host beacon) or MPC (player command). Once locked to a host's
channel and protocol, every BOOT press/release transmits MPB input frames
(sent twice for radio reliability, deduplicated by sequence byte) and the
on-board LED mirrors host MPC LED commands (off, solid, strobe, ping).

A press leaves on its LEADING edge: the loop samples BOOT every POLL_MS and
sends the first level that differs from the last one taken, then takes no
other for DEBOUNCE_MS (the contact's bounce). Waiting for the level to hold
DEBOUNCE_MS first put the whole debounce, and a 10 ms poll, in front of
every press (#353).

Holding BOOT for 5 s (or pressing RST) exits Button Mode and reboots cleanly
back into the normal Zero store host.
"""

import ticks
import time

PORT = 42
T_PORT = 7
PROTOS = (4, 3)
MAGIC = b"MP"
BCAST = b"\xff\xff\xff\xff\xff\xff"

# Common home/console channels first, then the rest of 2.4 GHz.
CHANNELS = (1, 6, 11, 2, 3, 4, 5, 7, 8, 9, 10, 12, 13)

DEBOUNCE_MS = 35
POLL_MS = 2
TRIPLE_WINDOW_MS = 1500
EXIT_HOLD_MS = 5000
SCAN_DWELL_MS = 160
KEEPALIVE_MS = 2000
HOST_TIMEOUT_MS = 8000
REPEAT_DELAY_MS = 20

# Hardware pins per Zero board: (boot_gpio, led_gpio, led_active_low, kind).
# A board not in this table has no Button Mode hardware (None, never 0).
BOARD_PINS = {
    "c3_zero": (9, 8, True, 1),
    "xiao_zero": (0, 21, True, 2),
}


def board_pins(board=None):
    """Return `(boot_gpio, led_gpio, led_active_low, kind)` for `board`, or
    None when this hardware has no Button Mode wiring."""
    if board is None:
        try:
            import moy_ota
            board = getattr(moy_ota, "BOARD", None)
        except Exception:  # noqa: BLE001
            board = None
    return BOARD_PINS.get(board)


def encode_frame(proto, body):
    """Wrap `body` in an ESP-NOW T_PORT frame for port 42."""
    return bytes((proto & 0xFF, T_PORT, PORT & 0xFF, (PORT >> 8) & 0xFF)) + body


def decode_frame(raw):
    """Parse a raw ESP-NOW frame; return `(proto, body)` for a port-42 MP
    frame, else None."""
    if raw is None or len(raw) < 7:
        return None
    proto = raw[0]
    if proto not in PROTOS or raw[1] != T_PORT:
        return None
    port = raw[2] | (raw[3] << 8)
    if port != PORT:
        return None
    body = bytes(raw[4:])
    if body[:2] != MAGIC:
        return None
    return proto, body


def hello_body(kind, name):
    """MPJ join/keepalive body: magic + 'J' + kind(1) + name(<=12 ASCII)."""
    raw = name.encode("ascii", "ignore")[:12] if isinstance(name, str) else bytes(name)[:12]
    return b"MPJ" + bytes((kind & 0xFF,)) + raw


def button_body(seq, btn, down):
    """MPB button event body: magic + 'B' + seq(1) + btn(1) + down(1)."""
    return b"MPB" + bytes((seq & 0xFF, btn & 0xFF, 1 if down else 0))


def parse_body(body):
    """Decode a port-42 MP body from a Host.

    Returns:
      ("H", mode, state, host_name)
      ("C", target_mac, slot, color, led_mode, name)
      or None for anything else.
    """
    if not body or len(body) < 3 or body[:2] != MAGIC:
        return None
    kind = body[2]
    if kind == 72 and len(body) >= 5:  # 'H'
        return ("H", body[3], body[4], body[5:21].decode("ascii", "ignore"))
    if kind == 67 and len(body) >= 12:  # 'C'
        mac = bytes(body[3:9])
        return ("C", mac, body[9], body[10], body[11], body[12:24].decode("ascii", "ignore"))
    return None


class ButtonTrigger:
    """Zero-allocation BOOT triple-tap detector polled from zero_host's loop."""

    def __init__(self, read_pressed, now_ms=None):
        self._read = read_pressed
        self._now = now_ms if now_ms is not None else ticks._ticks_ms
        self._pressed = False
        self._raw = False
        self._change_ms = 0
        self._t0 = 0
        self._t1 = 0
        self._taps = 0

    def poll(self):
        """Return True on the third debounced press within TRIPLE_WINDOW_MS."""
        now = self._now()
        raw = bool(self._read())
        if raw != self._raw:
            self._raw = raw
            self._change_ms = now
            return False
        if raw == self._pressed:
            return False
        if ticks._ticks_diff(now, self._change_ms) < DEBOUNCE_MS:
            return False
        self._pressed = raw
        if not raw:
            return False
        if self._taps == 0:
            self._t0 = now
            self._taps = 1
            return False
        if self._taps == 1:
            if ticks._ticks_diff(now, self._t0) <= TRIPLE_WINDOW_MS:
                self._t1 = now
                self._taps = 2
            else:
                self._t0 = now
                self._taps = 1
            return False
        if ticks._ticks_diff(now, self._t0) <= TRIPLE_WINDOW_MS:
            self._taps = 0
            return True
        if ticks._ticks_diff(now, self._t1) <= TRIPLE_WINDOW_MS:
            self._t0 = self._t1
            self._t1 = now
            self._taps = 2
            return False
        self._t0 = now
        self._taps = 1
        return False


def make_trigger(board=None):
    """Build a ButtonTrigger for this Zero board's BOOT pin, or None."""
    pins = board_pins(board)
    if pins is None:
        return None
    try:
        import machine
        pin = machine.Pin(pins[0], machine.Pin.IN, machine.Pin.PULL_UP)
    except Exception:  # noqa: BLE001 -- host or board without machine.Pin
        return None
    return ButtonTrigger(lambda: pin.value() == 0)


class ButtonSession:
    """ESP-NOW Button Mode state machine (injectable for host tests)."""

    def __init__(self, link, my_mac, kind, name, read_pressed, set_led,
                 now_ms=None, sleep_ms=None):
        self.link = link
        self.my_mac = bytes(my_mac)
        self.kind = kind
        self.name = name
        self._read = read_pressed
        self._led = set_led
        self._now = now_ms if now_ms is not None else ticks._ticks_ms
        self._sleep = sleep_ms if sleep_ms is not None else time.sleep_ms
        self._hello = hello_body(kind, name)

        self.host_mac = None
        self.host_proto = 4
        self.channel = CHANNELS[0]
        self._chan_idx = 0
        self._last_scan = 0
        self._last_host = 0
        self._last_hello = 0

        self._pressed = False
        self._edge_ms = 0
        self._press_ms = 0
        self._seq = 0
        self._retry_frame = None
        self._retry_at = 0

        # LED state: 0=off, 1=solid, 2=strobe, 3=ping
        self.led_mode = 0
        self._ping_until = 0
        self._flash_until = 0
        self._led_on = False

    def blink(self, count, on_ms=120, off_ms=120):
        for i in range(count):
            self._led(True)
            self._sleep(on_ms)
            self._led(False)
            if i + 1 < count:
                self._sleep(off_ms)

    def start(self):
        now = self._now()
        self.blink(3, 110, 110)
        self._last_scan = ticks._ticks_add(now, -SCAN_DWELL_MS)
        self._pressed = bool(self._read())
        self._edge_ms = now
        self._press_ms = now

    def _send_body(self, body, target=None, proto=None):
        mac = target if target is not None else (self.host_mac or BCAST)
        p = proto if proto is not None else self.host_proto
        try:
            self.link.send(mac, encode_frame(p, body))
        except OSError:
            pass

    def _send_hello_both(self):
        for p in PROTOS:
            self._send_body(self._hello, BCAST, p)

    def _handle_rx(self, now):
        for _ in range(12):
            mac, msg = self.link.irecv(0)
            if mac is None or msg is None:
                break
            parsed = decode_frame(msg)
            if parsed is None:
                continue
            proto, body = parsed
            pkt = parse_body(body)
            if pkt is None:
                continue
            src = bytes(mac)
            if pkt[0] == "H":
                self._lock_host(src, proto, now)
            elif pkt[0] == "C":
                target, _slot, _color, led_mode, _name = pkt[1], pkt[2], pkt[3], pkt[4], pkt[5]
                if target == self.my_mac or target == BCAST:
                    self._lock_host(src, proto, now)
                    if led_mode == 3:
                        self._ping_until = ticks._ticks_add(now, 700)
                    else:
                        self.led_mode = led_mode

    def _lock_host(self, src, proto, now):
        fresh = (self.host_mac != src) or (self.host_proto != proto)
        self.host_mac = src
        self.host_proto = proto
        self._last_host = now
        if fresh:
            try:
                self.link.add_peer(src)
            except OSError:
                pass
            self._send_body(self._hello, src, proto)
            self._last_hello = now
            self._ping_until = ticks._ticks_add(now, 400)

    def _update_led(self, now):
        want = False
        if self._ping_until and ticks._ticks_diff(self._ping_until, now) > 0:
            want = ((now // 90) & 1) == 0
        elif self._flash_until and ticks._ticks_diff(self._flash_until, now) > 0:
            want = True
        elif self.host_mac is None:
            # Gentle search pulse every 1.2 s while scanning channels.
            want = (now % 1200) < 50
        elif self.led_mode == 1:
            want = True
        elif self.led_mode == 2:
            want = ((now // 90) & 1) == 0
        if want != self._led_on:
            self._led_on = want
            self._led(want)

    def step(self):
        """Run one iteration of Button Mode. Return True to keep running,
        False once the 5 s exit hold completes."""
        now = self._now()
        self._handle_rx(now)

        # Retry pending press frame once for ESP-NOW packet-loss immunity.
        if self._retry_frame is not None and ticks._ticks_diff(now, self._retry_at) >= 0:
            mac, frame = self._retry_frame
            self._retry_frame = None
            try:
                self.link.send(mac, frame)
            except OSError:
                pass

        # The button's leading edge, its bounce locked out, + 5 s exit hold.
        raw = bool(self._read())
        if raw != self._pressed and ticks._ticks_diff(now, self._edge_ms) >= DEBOUNCE_MS:
            self._pressed = raw
            self._edge_ms = now
            if raw:
                self._press_ms = now
                self._seq = (self._seq + 1) & 0xFF
                body = button_body(self._seq, 1, True)
                target = self.host_mac or BCAST
                frame = encode_frame(self.host_proto, body)
                try:
                    self.link.send(target, frame)
                except OSError:
                    pass
                self._retry_frame = (target, frame)
                self._retry_at = ticks._ticks_add(now, REPEAT_DELAY_MS)
                self._flash_until = ticks._ticks_add(now, 70)
            else:
                body = button_body(self._seq, 1, False)
                self._send_body(body)

        if self._pressed and ticks._ticks_diff(now, self._press_ms) >= EXIT_HOLD_MS:
            self._led(False)
            self.blink(2, 260, 180)
            return False

        # Channel scan while unbonded; keepalive + timeout while locked.
        if self.host_mac is None:
            if ticks._ticks_diff(now, self._last_scan) >= SCAN_DWELL_MS:
                self.channel = CHANNELS[self._chan_idx]
                self._chan_idx = (self._chan_idx + 1) % len(CHANNELS)
                try:
                    self.link.channel(self.channel)
                except (OSError, AttributeError):
                    pass
                self._send_hello_both()
                self._last_scan = now
        else:
            if ticks._ticks_diff(now, self._last_host) >= HOST_TIMEOUT_MS:
                self.host_mac = None
                self.led_mode = 0
                self._last_scan = ticks._ticks_add(now, -SCAN_DWELL_MS)
            elif ticks._ticks_diff(now, self._last_hello) >= KEEPALIVE_MS:
                self._send_body(self._hello, self.host_mac, self.host_proto)
                self._last_hello = now

        self._update_led(now)
        return True


def enter(host=None, board=None):
    """Switch a running Zero into Button Mode until a 5 s BOOT hold or RST."""
    pins = board_pins(board)
    if pins is None:
        return
    boot_gpio, led_gpio, active_low, kind = pins
    import machine
    import moy_net

    print("ZERO button: entering Button Mode (BOOT=GPIO%d LED=GPIO%d)" % (boot_gpio, led_gpio))
    if host is not None:
        try:
            host.stop("button")
        except Exception:  # noqa: BLE001
            pass
    try:
        moy_net.wifi_off()
    except Exception:  # noqa: BLE001
        pass
    moy_net.wifi_on()
    mac = moy_net.wifi_mac() or b"\x00" * 6
    tail = "".join("%02X" % b for b in mac[-2:])
    default_name = ("C3-" if kind == 1 else "XIAO-") + tail

    link = moy_net.Link()
    link.config(rxbuf=2048)
    link.active(True)
    link.add_peer(BCAST)

    btn = machine.Pin(boot_gpio, machine.Pin.IN, machine.Pin.PULL_UP)
    led = machine.Pin(led_gpio, machine.Pin.OUT)

    def _set_led(on):
        led.value(0 if (on if active_low else not on) else 1)

    _set_led(False)
    sess = ButtonSession(link, mac, kind, default_name, lambda: btn.value() == 0, _set_led)
    sess.start()
    try:
        while sess.step():
            time.sleep_ms(POLL_MS)
    finally:
        _set_led(False)
        try:
            link.active(False)
        except Exception:  # noqa: BLE001
            pass
    print("ZERO button: exiting Button Mode -> reboot")
    machine.reset()
