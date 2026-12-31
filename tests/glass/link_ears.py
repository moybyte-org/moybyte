"""Who hears whom on the radio link: a Zero, a console and a second Zero as a
third ear, all three sending numbered frames at once and noting whose
arrived, while the console steps through transmit powers. The third ear tells
a sender that is bad or an air that is full (it misses the same frames) from
one receiver that is deaf (it hears them all): on 2026-12-30 a CoreS3 at
20 dBm reached the XIAO beside it with 2 to 5 % of its frames and a C3 with
98, and from 14 dBm down the XIAO heard 92 to 98 %
(docs/netplay_v1.md §4). Between two consoles tools/link_bench.py does it.

No suite collects it by its name. Named, it runs, on boards nobody else holds:

    MOYBYTE_GLASS_BOARD=xiao_zero MOYBYTE_GLASS_PORT=$(tools/board.py xiao_zero port) \\
    MOYBYTE_GLASS_PEER=cores3 MOYBYTE_GLASS_PEER_PORT=$(tools/board.py cores3 port) \\
    EAR=$(tools/board.py c3_zero port) DBM=20,2,14,5,20 \\
    .venv/bin/python -m pytest tests/glass/link_ears.py -q -s -p no:cacheprovider

A line a pair and round: the share heard, then the frames in the order they
were sent, `#` all of a stretch, `+` some, `.` none. The console is given back
at full power; restart the third ear after (`tools/board.py c3_zero reboot`)."""

import ast
import os
import threading
import time

import serial

import board
import glass
import zero_glass as Z
from glass.test_pair import _partner
from glass.test_web import _needs_password, zero  # noqa: F401 -- the fixture

UP = """import network, moy_net, struct, time
_w = network.WLAN(0); _w.active(True)
ws._pl = _l = moy_net.Link(); _l.active(True)
_w.config(channel=%d)
try:
    _l.add_peer(b'\\xff' * 6)
except OSError:
    pass
"""
BOTH = """import struct, time
def _go(_l, n, step, me):
    b = bytes((0xee, me)) + b'p' * 90
    r = {}; o = 0
    t0 = time.ticks_ms(); i = 0
    while time.ticks_diff(time.ticks_ms(), t0) < n * step + 2000:
        if i < n and time.ticks_diff(time.ticks_ms(), t0) >= 1000 + i * step:
            try:
                _l.send(b'\\xff' * 6, struct.pack('<HI', i, time.ticks_ms()) + b)
            except OSError:
                o += 1
            i += 1
        m, d = _l.irecv(0)
        if m is None:
            time.sleep_ms(1); continue
        if len(d) > 7 and d[6] == 0xee:
            r.setdefault(d[7], []).append(struct.unpack('<H', d)[0])
    return (o, r, _l.stats()[1])
"""
LINK = "import moy_net\n_l = moy_net.Link(); _l.active(True)\ntry:\n    _l.add_peer(b'\\xff' * 6)\nexcept OSError:\n    pass\n"
DOWN = "ws._pl.active(False)\ndel ws._pl"


def bar(n, r, w=60):
    h = set(r); o = ''
    for j in range(w):
        a, b = j*n//w, (j+1)*n//w
        x = sum(k in h for k in range(a, b))
        o += '#' if x * 10 >= 9 * (b - a) else '+' if x else '.'
    return o


def test_who_hears_whom(zero):  # noqa: F811
    _needs_password(zero)
    ch = zero.peek("__import__('network').WLAN(0).config('channel')")
    print("EARS zero ch", ch, "rssi", zero.peek("__import__('network').WLAN(0).status('rssi')"))
    _partner("desk")
    c = board.attach(glass.PEER, board.boards(), glass.PEER_PORT)
    s3 = serial.Serial(); s3.port = os.environ["EAR"]; s3.baudrate = 115200; s3.timeout = 0.1; s3.dtr = False; s3.rts = False; s3.open()
    e = Z.Repl(s3); e.enter(clean=False)
    n, step = 150, 15
    IDS = {1: glass.PEER, 2: glass.BOARD, 3: "ear"}
    try:
        e.run("import network\n_w = network.WLAN(0); _w.active(True)\n" + LINK + "_w.config(channel=%d)\n" % ch + BOTH)
        print("EARS ear channel", e.eval("_w.config('channel')"), "ps", e.eval("moy_net.wifi_ps()"))
        c.pyexec(UP % ch, strict=True); c.pyexec(BOTH + "ws._go = _go", strict=True)
        for dbm in [int(d) for d in os.environ.get("DBM", "20,2,14,5,20").split(",")]:
            got = {}
            c.pyexec("import network\nnetwork.WLAN(0).config(txpower=%d)" % dbm, strict=True)
            print("EARS", glass.PEER, "sends at", dbm, "dBm, reads", c.pyval("__import__('network').WLAN(0).config('txpower')"))
            with zero.quiet() as r:
                print("EARS the Zero joined", r.eval("__import__('network').WLAN(0).isconnected()"), "channel", r.eval("__import__('network').WLAN(0).config('channel')"))
                a = threading.Thread(target=lambda: got.update(c=c.pyval("ws._go(ws._pl, %d, %d, 1)" % (n, step), timeout=30, strict=True)))
                b = threading.Thread(target=lambda: got.update(e=e.eval("_go(_l, %d, %d, 3)" % (n, step), 30)))
                a.start(); b.start()
                out = r.run(LINK + BOTH + "print(repr(_go(_l, %d, %d, 2)))\n_l.active(False)" % (n, step), 30)
                a.join(); b.join()
            z = ast.literal_eval(out.strip().splitlines()[-1])
            print("EARS", time.strftime("%H:%M:%S"))
            for name, me, g in ((IDS[1], 1, got["c"]), (IDS[2], 2, z), (IDS[3], 3, got["e"])):
                for src in IDS:
                    if src != me:
                        q = g[1].get(src, [])
                        print("EARS   %10s > %-10s %3d%% %s" % (IDS[src], name, 100*len(q)//n, bar(n, q)))
    finally:
        try:
            e.run("_l.active(False)\n_w.active(False)")
            s3.write(b"import zero_host\nzero_host.pump()\x04"); s3.flush()
        finally:
            s3.close()
        try:
            c.pyexec("import network\nnetwork.WLAN(0).config(txpower=20)"); c.pyexec(DOWN)
        finally:
            c.close()
        _partner("desk")
