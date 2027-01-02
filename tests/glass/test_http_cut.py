"""An answer that stops short of what it promised, over the board's own lwIP
and mbedtls (native/moy_net/moy_ota.c's body_read): a failure to an app's
stream and kept body, to Get Carts' reads and to the updater's over TLS,
however the connection ends, and one that promised nothing ends with it."""

import glass
import on_glass
from cut_server import SENT, CutServer, certificate
from glass import needs
from push_cart_wifi import _lan_ip

READERS = """
import dev_http, moy_net, time
def _ends(read):
    n, t0 = 0, time.ticks_ms()
    try:
        while time.ticks_diff(time.ticks_ms(), t0) < 9000:
            k = read()
            if k is None:
                return "ended", n
            n += k
            time.sleep_ms(2)
    except OSError as e:
        return e.args[0], n
    return "slow", n
def _stream(url):
    r = dev_http.stream(url, 4096)
    def read():
        r.state()
        k = len(r.read(1000))
        return None if not k and r.ended() else k
    try:
        return _ends(read)
    finally:
        r.close()
def _kept(url):
    r = dev_http.get(url, 16384)
    def read():
        st = r.state()
        return 0 if st is None else None
    try:
        end, n = _ends(read)
        return end, len(r.body()) if end == "ended" else 0
    finally:
        r.close()
def _reads(url):
    h, buf = moy_net.http_open(url, "t")[0], bytearray(1000)
    try:
        return _ends(lambda: moy_net.http_readinto(h, buf) or None)
    finally:
        moy_net.http_close(h)
ws._cut = {"stream": _stream, "kept": _kept, "reads": _reads}
"""
EIO, ECONNRESET = 5, 104


@needs("console", "http")
def test_an_answer_cut_short_is_a_failure_on_every_road(board, tmp_path):
    plain, sealed = CutServer(_lan_ip()), CutServer(_lan_ip(), certificate(tmp_path))
    board.pyexec("ws.spine.wifi_hold('sh')", timeout=20, strict=True)     # a hold that dials
    try:
        on_glass.station_joined(board)
        board.pyexec(READERS, strict=True)
        wrong = []
        for says in ("whole", "nothing", "short", "chunks"):
            for ends in ("close", "reset") if says in ("short", "chunks") else ("close",):
                for how in ("stream", "kept", "reads"):
                    got = board.pyval("ws._cut[%r](%r)" % (how, "%s/%s/%s" % (plain.url, says, ends)),
                                      timeout=40, strict=True)
                    print("\nCUT %-7s %-7s %-7s %r" % (says, ends, how, got))
                    ok = (got == ("ended", SENT) if says in ("whole", "nothing")
                          else got[0] == EIO if ends == "close" else got[0] in (EIO, ECONNRESET))
                    if not ok:
                        wrong.append((says, ends, how, got))
        # The updater's answer, which checks no certificate: TLS a computer's own can speak.
        for says in ("nothing", "short", "chunks"):
            for ends in ("close", "goodbye", "reset") if says != "nothing" else ("close", "goodbye"):
                got = board.pyval("__import__('moy_net').ota_check(%r, %r, False)"
                                  % ("%s/%s/%s" % (sealed.url, says, ends), glass.BOARD), timeout=40, strict=True)
                print("\nCUT tls %-7s %-7s %r" % (says, ends, got))
                broke = str(got[1]).startswith("net error")
                if got[0] != -1 or broke != (says != "nothing"):
                    wrong.append(("tls", says, ends, got))
        assert plain.asked and sealed.asked, "nothing reached this computer"
        assert not wrong, wrong
    finally:
        board.pyexec("ws._cut = None\n__import__('moy_net').ota_cancel()")
        board.pyexec("ws.spine.wifi_release('sh')")
        plain.stop()
        sealed.stop()
