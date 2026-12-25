#!/usr/bin/env python3
"""A bench match between two consoles, and what it measured: the ticks a
second, the stalls, each way's delivery of input packets and the radio
service's lanes (docs/netplay_v1.md §3's net= and lock=, #350).

    tools/match_bench.py cores3 p4                         # Brick Siege, 60 s
    tools/match_bench.py cores3 p4 --cart "Harpoon Pop" --seconds 120

The first board hosts the cart's lobby with the world check armed (`link
check on`, `link host`), the second joins it (`link look`, `link join`), the
host starts it (`link start`), and after --settle seconds the two sessions
are read --seconds apart. A row a console: ticks/s, its stalled ticks as a
share of its ticks, its stall ms a second (lock='s stall), its late ms a
second, the input delay it ended at, the input packets it took and sent a
second (a reply or resend the peer took counts in its `in`), the world
check's first disagreement, and the lanes' counts over the window where its
image has them.

With --page host (or guest) that console serves its browser console all along,
and three windows follow the first with a page signed in on it: open and left
alone, reading the carts, and saving 32 KB, each every 3 s
(tests/board_page.py): what the match then reads as beside the first window is
what a page costs it. One console
only: serving holds it on its access point's channel, which the other follows,
and two held on two channels cannot meet (docs/netplay_v1.md).

Both are given back at their launcher with the link stopped and its lease
let go (`link off`)."""

import argparse
import base64
import json
import os
import subprocess
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import board  # noqa: E402
import board_session  # noqa: E402

# The kernel's match (ws.link's Match), whichever tier plays the cart: a Lua
# run's lockstep is the kernel Player's and leaves ws.netplay unset.
SAMPLE = ("(lambda m, r: None if m is None or not m.live else (m.frame, m.stall_ticks, "
          "m.stall_ms, m.late_ms, m.packets_in, m.packets_out, m.delay, m.checks, "
          "(m.desync, m.desync_kind) if m.desync >= 0 else None, "
          "r.lanes() if hasattr(r, 'lanes') else None))"
          "(getattr(ws.link, '_m', None), getattr(ws.link, 'radio', None))")
LANES = ("rt_puts", "rt_sent", "rt_replaced", "rt_replies", "rt_resent", "rt_failed",
         "rel_sent", "rel_full", "rel_failed")


def _link(b, line, timeout=30.0):
    out = b.cmd("link " + line, wait_for="LINK ", timeout=timeout)
    if not out or "LINK " not in out:
        return None
    return json.loads(out.split("LINK ", 1)[1])


def _sample(b):
    return b.pyval(SAMPLE, timeout=20.0)


def _serve(b):
    """`b`'s browser console switched on: its address."""
    b.pyval("ws.web.turn(True, show=False) or 1", timeout=20)
    end = time.time() + 90
    while time.time() < end:
        url = b.pyval("ws.webhost.serving and ws.webhost.url() or ''", timeout=20) or ""
        if "//" in url and "//0.0.0.0" not in url:
            return url.split("#", 1)[0].rstrip("/")
        time.sleep(1.0)
    raise SystemExit("a console did not serve on a network")


def _page(b, url, seconds, work):
    link = b.pyval("ws.webhost.paired_url()", timeout=60)
    t = urllib.parse.parse_qs(link.split("#", 1)[1])["t"][0]
    token = base64.urlsafe_b64decode(t + "=" * (-len(t) % 4)).hex()
    return subprocess.Popen(
        [sys.executable, os.path.join(os.path.dirname(HERE), "tests", "board_page.py"), url,
         token, "--seconds", str(seconds), "--work", work], stdout=subprocess.PIPE, text=True)


def _window(a, boards, what):
    """One window's rows, `what` its name; False where the match ended in it."""
    t0, s0 = time.time(), {n: _sample(b) for n, b in boards.items()}
    time.sleep(a.seconds)
    t1, s1 = time.time(), {n: _sample(b) for n, b in boards.items()}
    if None in s0.values() or None in s1.values():
        print("a match ended inside the window: %s %s" % (s0, s1), file=sys.stderr)
        return False
    dt = t1 - t0
    print("%s %s, %.0f s%s:" % (a.cart, "%s hosts %s" % (a.host, a.guest), dt,
                                ", " + what if what else ""))
    print("%-8s %7s %7s %9s %8s %5s %9s %6s  lanes" % (
        "console", "ticks/s", "stall%", "stall ms/s", "late ms/s", "delay", "in/out/s",
        "desync"))
    for n in boards:
        x0, x1 = s0[n], s1[n]
        frames = x1[0] - x0[0]
        lanes = None
        if x0[9] is not None and x1[9] is not None:
            lanes = {k: v1 - v0 for k, v0, v1 in zip(LANES, x0[9], x1[9])}
        print("%-8s %7.1f %6.1f%% %10.1f %9.1f %5d %9s %6s  %s" % (
            n, frames / dt, 100.0 * (x1[1] - x0[1]) / max(1, frames),
            (x1[2] - x0[2]) / dt, (x1[3] - x0[3]) / dt, x1[6],
            "%d/%d" % ((x1[4] - x0[4]) / dt, (x1[5] - x0[5]) / dt),
            "-" if x1[8] is None else "%d:%s" % (x1[8][0], ("inputs", "worlds")[
                x1[8][1] - 1]), lanes), flush=True)
    return True


def main(argv=None):
    ids = sorted(board.boards())
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("host", choices=ids)
    ap.add_argument("guest", choices=ids)
    ap.add_argument("--cart", default="Brick Siege")
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--settle", type=float, default=8.0)
    ap.add_argument("--realtime", choices=("on", "off"), default="on",
                    help="the radio service's real-time lane on both (off: the A/B's other side)")
    ap.add_argument("--check", choices=("on", "off"), default="on",
                    help="the desync check's world digest every checkpoint (a console's "
                         "own play runs without it)")
    ap.add_argument("--page", choices=("host", "guest"),
                    help="three more windows, a page on that console: open, reading, saving")
    a = ap.parse_args(argv)
    dirs = board.boards()
    with board_session.take(a.host), board_session.take(a.guest):
        h, g = (board.attach(n, dirs) for n in (a.host, a.guest))
        paged = {"host": a.host, "guest": a.guest}.get(a.page)
        boards = {a.host: h, a.guest: g}
        try:
            url = _serve(boards[paged]) if paged else None
            rt = a.realtime == "on"
            for b in (h, g):
                _link(b, "check " + a.check)
                b.pyval("__import__('moy_net').Link().config(realtime=%r) or 1" % rt,
                        timeout=10.0)
            _link(h, "host " + a.cart)
            _link(g, "look " + a.cart)
            end = time.time() + 60
            while time.time() < end:
                st = _link(g, "join " + a.cart)
                lob = (st or {}).get("lobby") or {}
                if lob.get("joined"):
                    break
                time.sleep(1.0)
            else:
                print("the guest never joined the host's lobby", file=sys.stderr)
                return 1
            end = time.time() + 30
            while time.time() < end:
                lob = (_link(h, "") or {}).get("lobby") or {}
                if lob.get("has_guest") and lob.get("guest_ready"):
                    break
                time.sleep(0.5)
            _link(h, "start")
            end = time.time() + 60
            while time.time() < end and (_sample(h) is None or _sample(g) is None):
                time.sleep(1.0)
            time.sleep(a.settle)
            if not _window(a, boards, "no page" if a.page else None):
                return 1
            for work in ("open", "read", "save") if paged else ():
                page = _page(boards[paged], url, a.seconds + 6, work)
                time.sleep(4.0)
                ok = _window(a, boards, "a page on %s, %s" % (paged, work))
                said = (page.communicate(timeout=60)[0].strip().splitlines() or ["nothing"])[-1]
                print("%-8s page: %s" % (paged, said), flush=True)
                if page.returncode == 0:
                    boards[paged].pyval("__import__('moy_net').web_key_drop(%r)"
                                        % json.loads(said)["kid"], timeout=20)
                if not ok or page.returncode:
                    return 1
        finally:
            for b in (h, g):
                try:
                    b.pyval("__import__('moy_net').Link().config(realtime=True) or 1",
                            timeout=10.0)
                    _link(b, "leave")
                    _link(b, "check off")
                    b.leave_cart()
                    _link(b, "off")
                    if b is boards.get(paged):
                        b.pyval("ws.web.turn(False) or 1", timeout=20)
                finally:
                    b.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
