#!/usr/bin/env python3
"""The radio's delivery between two consoles, by PHY rate and transmit
power, both ways: the bench behind a match's setting (docs/netplay_v1.md §4,
#350).

    tools/link_bench.py cores3 p4                      # the default sweep
    tools/link_bench.py cores3 p4 --rates 24,12 --powers 80,60 --n 300

Each board brings its kernel link up at the launcher (the WiFi lease's
`link` row, the ring the kernel owns), with no match on it, so the bench
reads the ring itself. For each setting one board sends N frames of a match
input's size (26 bytes: a 23-byte header and three frames of input, varied
bytes) GAP ms apart at that rate and transmit ceiling, and the other counts
those it heard; then the other way. A row a setting: delivery each way, and
the longest run of frames lost in a row. Both boards are given back with the
link down, the lease let go and the transmit ceiling at full.

Powers are esp_wifi_set_max_tx_power's quarter dBm (80 = 20 dBm). Rates are
moy_net's (and ESP-IDF's wifi_phy_rate_t) names: 54, 24, 12, 6 (OFDM) and 1
(DSSS long preamble)."""

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import board  # noqa: E402
import board_session  # noqa: E402

RATES = {54: 0x0C, 36: 0x0D, 24: 0x09, 18: 0x0E, 12: 0x0A, 9: 0x0F, 6: 0x0B, 11: 0x03, 1: 0x00}
FULL = 80

SETUP = r"""
import moy_net
ws.spine.wifi_hold('link')
from device_wifi import kernel_wlan
_w = kernel_wlan()
_w.active(True)
_bl = ws._g.get('bench_link')
if _bl is None:
    _bl = moy_net.Link()
    _bl.config(rxbuf=32768)
    _bl.active(True)
    _bl.add_peer(b'\xff' * 6)
    ws._g['bench_link'] = _bl
ws._g['bench_mac'] = bytes(_w.config('mac'))

def _bench_send(rate, power, n, gap, tag):
    import time
    bl = ws._g['bench_link']
    bl.config(rate=rate)
    got = bl.config(txpower=power)
    b = bytearray(26)
    sent = 0
    for i in range(n):
        b[0] = 0xB7
        b[1] = tag
        b[2] = i & 255
        b[3] = i >> 8
        for k in range(4, 26):
            b[k] = (i * 31 + k * 7 + tag) & 255
        try:
            bl.send(b'\xff' * 6, b)
            sent += 1
        except OSError:
            pass
        time.sleep_ms(gap)
    return (sent, got)

def _bench_count(src, tag, n):
    bl = ws._g['bench_link']
    seen = bytearray(n)
    while True:
        mac, msg = bl.irecv(0)
        if mac is None:
            break
        if bytes(mac) == src and len(msg) == 26 and msg[0] == 0xB7 and msg[1] == tag:
            i = msg[2] | (msg[3] << 8)
            if i < n:
                seen[i] = 1
    got = sum(seen)
    run = worst = 0
    for s in seen:
        run = 0 if s else run + 1
        worst = max(worst, run)
    return (got, worst)

def _bench_down():
    bl = ws._g.pop('bench_link', None)
    if bl is not None:
        bl.config(txpower=80)
        bl.active(False)
    ws.spine.wifi_release('link')
    return 1

ws._g['bench_send'] = _bench_send
ws._g['bench_count'] = _bench_count
ws._g['bench_down'] = _bench_down
"""


def _channel(b):
    return b.pyval("ws._g['bench_link'].channel()", timeout=10.0, strict=True)


def main(argv=None):
    ids = sorted(board.boards())
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("a", choices=ids)
    ap.add_argument("b", choices=ids)
    ap.add_argument("--rates", default="54,24,12,6,1")
    ap.add_argument("--powers", default="80,68,60,52,44")
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--gap", type=int, default=16, help="ms between frames")
    ap.add_argument("--channel", type=int, default=1,
                    help="where two free stations meet (a pinned one decides)")
    a = ap.parse_args(argv)
    dirs = board.boards()
    with board_session.take(a.a), board_session.take(a.b):
        bs = {n: board.attach(n, dirs) for n in (a.a, a.b)}
        try:
            for n, b in bs.items():
                if not b.pyexec(SETUP, timeout=30.0):
                    print("%s: setup failed: %s" % (n, b.last_error), file=sys.stderr)
                    return 1
            chs = {n: _channel(b) for n, b in bs.items()}
            pinned = [-c for c in chs.values() if c < 0]
            ch = pinned[0] if pinned else a.channel
            for n, b in bs.items():
                if chs[n] > 0:
                    b.pyval("ws._g['bench_link'].channel(%d)" % ch, timeout=10.0)
            chs = {n: _channel(b) for n, b in bs.items()}
            print("channels: %s" % chs)
            if len({abs(c) for c in chs.values()}) != 1:
                print("the two boards are on different channels", file=sys.stderr)
                return 1
            macs = {n: b.pyval("ws._g['bench_mac']", timeout=10.0, strict=True)
                    for n, b in bs.items()}
            print("%-5s %-6s %-22s %-22s" % ("rate", "power",
                                             "%s->%s" % (a.a, a.b), "%s->%s" % (a.b, a.a)))
            tag = 0
            for rate in [int(r) for r in a.rates.split(",")]:
                for power in [int(p) for p in a.powers.split(",")]:
                    cells = []
                    for src, dst in ((a.a, a.b), (a.b, a.a)):
                        tag = (tag + 1) & 255
                        bs[dst].pyval("ws._g['bench_count'](b'', 0, 1)", timeout=20.0)
                        sent, held = bs[src].pyval(
                            "ws._g['bench_send'](%d, %d, %d, %d, %d)"
                            % (RATES[rate], power, a.n, a.gap, tag),
                            timeout=30.0 + a.n * a.gap / 1000.0, strict=True)
                        got, worst = bs[dst].pyval(
                            "ws._g['bench_count'](%r, %d, %d)" % (macs[src], tag, a.n),
                            timeout=20.0, strict=True)
                        cells.append("%5.1f%% run %-3d (%d)" % (100.0 * got / max(1, sent),
                                                               worst, held))
                    print("%-5s %-6s %-22s %-22s" % ("%dM" % rate, power, cells[0], cells[1]),
                          flush=True)
        finally:
            for b in bs.values():
                try:
                    b.pyval("ws._g['bench_down']()", timeout=20.0)
                finally:
                    b.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
